"""Tests unitaires de la logique de re-etalonnage de Tout (i2c-FL.py).

Lancement :
    cd whitebox-raspberry-ezo && python3 -m pytest tests/
    # ou sans pytest :
    cd whitebox-raspberry-ezo && python3 tests/test_recalibration.py
"""

import datetime
import importlib.util
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_PKG_DIR = os.path.dirname(_HERE)
sys.path.insert(0, _PKG_DIR)

_MODULE_PATH = os.path.join(_PKG_DIR, "i2c-FL.py")
_spec = importlib.util.spec_from_file_location("i2c_fl", _MODULE_PATH)
i2c_fl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(i2c_fl)


class TestInNightWindow(unittest.TestCase):
    def test_fenetre_simple_dedans(self):
        now = datetime.datetime(2026, 7, 30, 3, 0)
        self.assertTrue(i2c_fl._in_night_window(now, "01:00", "05:00"))

    def test_fenetre_simple_dehors(self):
        now = datetime.datetime(2026, 7, 30, 6, 0)
        self.assertFalse(i2c_fl._in_night_window(now, "01:00", "05:00"))

    def test_fenetre_chevauche_minuit_dedans_avant_minuit(self):
        now = datetime.datetime(2026, 7, 30, 23, 45)
        self.assertTrue(i2c_fl._in_night_window(now, "23:30", "00:00"))

    def test_fenetre_chevauche_minuit_dedans_a_minuit_pile(self):
        now = datetime.datetime(2026, 7, 31, 0, 0)
        self.assertTrue(i2c_fl._in_night_window(now, "23:30", "00:00"))

    def test_fenetre_chevauche_minuit_dehors(self):
        now = datetime.datetime(2026, 7, 30, 12, 0)
        self.assertFalse(i2c_fl._in_night_window(now, "23:30", "00:00"))

    def test_fenetre_chevauche_minuit_juste_avant_debut(self):
        now = datetime.datetime(2026, 7, 30, 23, 29)
        self.assertFalse(i2c_fl._in_night_window(now, "23:30", "00:00"))

    def test_horaires_invalides_utilisent_les_defauts(self):
        now = datetime.datetime(2026, 7, 30, 3, 0)
        self.assertTrue(i2c_fl._in_night_window(now, "invalide", "aussi_invalide"))


class TestIsTinStable(unittest.TestCase):
    def test_historique_vide(self):
        self.assertFalse(i2c_fl._is_tin_stable(i2c_fl.deque(), 900.0, 0.2))

    def test_fenetre_trop_courte(self):
        history = i2c_fl.deque([(0.0, 28.0), (500.0, 28.05)])
        self.assertFalse(i2c_fl._is_tin_stable(history, 900.0, 0.2))

    def test_stable(self):
        history = i2c_fl.deque([(0.0, 27.93), (450.0, 27.98), (900.0, 28.05)])
        self.assertTrue(i2c_fl._is_tin_stable(history, 900.0, 0.2))

    def test_instable(self):
        history = i2c_fl.deque([(0.0, 27.80), (450.0, 28.00), (900.0, 28.30)])
        self.assertFalse(i2c_fl._is_tin_stable(history, 900.0, 0.2))


class TestPerformRecalibration(unittest.TestCase):
    def setUp(self):
        self._orig_path = i2c_fl._CALIBRATION_STATE_PATH
        fd, self._tmp_path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.remove(self._tmp_path)  # doit demarrer inexistant, comme un vrai premier lancement
        i2c_fl._CALIBRATION_STATE_PATH = self._tmp_path

    def tearDown(self):
        i2c_fl._CALIBRATION_STATE_PATH = self._orig_path
        for path in (self._tmp_path, self._tmp_path + ".tmp"):
            if os.path.exists(path):
                os.remove(path)

    def test_correction_normale_appliquee(self):
        etalonnage = [0.0, -1.82, 0.0]
        applied, streak = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=30.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-07-30 23:45:00",
        )
        self.assertTrue(applied)
        self.assertAlmostEqual(etalonnage[2], -2.0)
        self.assertEqual(streak, 0)

    def test_correction_excessive_refusee_en_auto(self):
        etalonnage = [0.0, -1.82, 0.0]
        applied, streak = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-07-30 23:45:00",
        )
        self.assertFalse(applied)
        self.assertIsNone(streak)
        self.assertEqual(etalonnage[2], 0.0)  # inchange

    def test_correction_excessive_appliquee_en_manuel(self):
        etalonnage = [0.0, -1.82, 0.0]
        applied, _streak = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="MANUEL",
            max_delta_c=8.0, enforce_max=False, heure_actuelle="2026-07-30 23:45:00",
            pump_on=False,
        )
        self.assertTrue(applied)
        self.assertAlmostEqual(etalonnage[2], -12.0)

    def test_streak_notable_incremente_puis_reset(self):
        etalonnage = [0.0, -1.82, 0.0]
        # 1ere correction notable (> notable_c=2.0) : streak passe a 1.
        _applied, streak1 = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=25.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-07-29 23:45:00",
            notable_c=2.0,
        )
        self.assertEqual(streak1, 1)
        # 2e nuit, encore notable : streak passe a 2.
        _applied, streak2 = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=25.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-07-30 23:45:00",
            notable_c=2.0,
        )
        self.assertEqual(streak2, 2)
        # 3e nuit, correction faible (non notable) : streak revient a 0.
        _applied, streak3 = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=27.9, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-07-31 23:45:00",
            notable_c=2.0,
        )
        self.assertEqual(streak3, 0)


class TestRecalRefusalStreak(unittest.TestCase):
    """Le refus AUTO d'un re-etalonnage (garde-fou de securite) peut se
    reproduire a chaque cycle de mesure tant que les conditions nocturnes
    restent reunies : le compteur de refus consecutifs ne doit avancer qu'une
    fois par jour calendaire, et revenir a zero des qu'une correction est a
    nouveau appliquee avec succes (cf. regression du 19/12/2026 : un refus
    reste bloque silencieusement 40 jours faute d'un tel suivi)."""

    def setUp(self):
        self._orig_path = i2c_fl._CALIBRATION_STATE_PATH
        fd, self._tmp_path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.remove(self._tmp_path)
        i2c_fl._CALIBRATION_STATE_PATH = self._tmp_path

    def tearDown(self):
        i2c_fl._CALIBRATION_STATE_PATH = self._orig_path
        for path in (self._tmp_path, self._tmp_path + ".tmp"):
            if os.path.exists(path):
                os.remove(path)

    def _refused_streak(self):
        return (i2c_fl._load_calibration_state() or {}).get("refused_streak", 0)

    def test_refus_repete_meme_jour_ne_compte_qu_une_fois(self):
        etalonnage = [0.0, -1.82, 0.0]
        for _ in range(5):
            applied, streak = i2c_fl._perform_recalibration(
                etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="AUTO",
                max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-12-18 23:45:00",
            )
            self.assertFalse(applied)
            self.assertIsNone(streak)
        self.assertEqual(self._refused_streak(), 1)

    def test_refus_jours_consecutifs_incremente(self):
        etalonnage = [0.0, -1.82, 0.0]
        i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-12-18 23:45:00",
        )
        i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-12-19 03:30:00",
        )
        self.assertEqual(self._refused_streak(), 2)

    def test_refus_plafond_absolu_compte_aussi(self):
        etalonnage = [0.0, -1.82, 10.0]
        applied, streak = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=22.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-12-18 23:45:00",
            max_abs_offset_c=6.0,
        )
        self.assertFalse(applied)
        self.assertIsNone(streak)
        self.assertEqual(self._refused_streak(), 1)

    def test_succes_remet_le_compteur_de_refus_a_zero(self):
        etalonnage = [0.0, -1.82, 0.0]
        i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-12-18 23:45:00",
        )
        i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="AUTO",
            max_delta_c=8.0, enforce_max=True, heure_actuelle="2026-12-19 03:30:00",
        )
        self.assertEqual(self._refused_streak(), 2)
        # Un re-etalonnage MANUEL (hors garde-fou) debloque la situation.
        applied, _streak = i2c_fl._perform_recalibration(
            etalonnage, tin_calibree=28.0, tout_calibree=40.0, reason="MANUEL",
            max_delta_c=8.0, enforce_max=False, heure_actuelle="2026-12-19 10:00:00",
            pump_on=False,
        )
        self.assertTrue(applied)
        self.assertEqual(self._refused_streak(), 0)


if __name__ == "__main__":
    unittest.main()
