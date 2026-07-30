"""Tests unitaires des fonctions de parsing pures de i2c-FL.py.

Lancement :
    cd whitebox-raspberry-ezo && python3 -m pytest tests/
    # ou sans pytest :
    cd whitebox-raspberry-ezo && python3 tests/test_parsing.py
"""

import importlib.util
import os
import sys
import unittest

# Charge i2c-FL.py (nom avec tiret -> import via importlib).
_HERE = os.path.dirname(os.path.abspath(__file__))
_PKG_DIR = os.path.dirname(_HERE)
sys.path.insert(0, _PKG_DIR)  # pour resoudre "from AtlasI2C import AtlasI2C"

_MODULE_PATH = os.path.join(_PKG_DIR, "i2c-FL.py")
_spec = importlib.util.spec_from_file_location("i2c_fl", _MODULE_PATH)
i2c_fl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(i2c_fl)


class TestExtractFloat(unittest.TestCase):
    def test_entier(self):
        self.assertEqual(i2c_fl._extract_float("42"), 42.0)

    def test_decimal(self):
        self.assertAlmostEqual(i2c_fl._extract_float("7.24"), 7.24)

    def test_negatif(self):
        self.assertAlmostEqual(i2c_fl._extract_float("-3.551"), -3.551)

    def test_valeur_dans_texte(self):
        self.assertAlmostEqual(i2c_fl._extract_float("temp: 21.5 C"), 21.5)

    def test_aucune_valeur(self):
        self.assertIsNone(i2c_fl._extract_float("pas de nombre"))

    def test_chaine_vide(self):
        self.assertIsNone(i2c_fl._extract_float(""))


class TestParseEzoReadingLine(unittest.TestCase):
    def test_success_valeur(self):
        ok, raw, value = i2c_fl._parse_ezo_reading_line(
            "Success pH 99 Nom: 7.24"
        )
        self.assertTrue(ok)
        self.assertAlmostEqual(value, 7.24)

    def test_success_negatif(self):
        ok, _raw, value = i2c_fl._parse_ezo_reading_line("Success RTD 102: -1.5")
        self.assertTrue(ok)
        self.assertAlmostEqual(value, -1.5)

    def test_error_ligne(self):
        ok, raw, value = i2c_fl._parse_ezo_reading_line("Error RTD 102: 254")
        self.assertFalse(ok)
        self.assertIsNone(value)

    def test_ligne_vide(self):
        ok, raw, value = i2c_fl._parse_ezo_reading_line("")
        self.assertFalse(ok)
        self.assertEqual(raw, "empty")
        self.assertIsNone(value)

    def test_success_sans_nombre(self):
        ok, _raw, value = i2c_fl._parse_ezo_reading_line("Success pH 99: NA")
        self.assertFalse(ok)
        self.assertIsNone(value)

    def test_espaces_autour(self):
        ok, _raw, value = i2c_fl._parse_ezo_reading_line("  Success pH 99: 6.9  ")
        self.assertTrue(ok)
        self.assertAlmostEqual(value, 6.9)


class TestAggregate(unittest.TestCase):
    def test_liste_vide(self):
        self.assertIsNone(i2c_fl._aggregate([]))

    def test_que_des_none(self):
        self.assertIsNone(i2c_fl._aggregate([None, None]))

    def test_un_seul(self):
        self.assertAlmostEqual(i2c_fl._aggregate([7.2]), 7.2)

    def test_moyenne_simple_moins_de_4(self):
        # < 4 echantillons : moyenne simple, pas de rejet d'extremes.
        self.assertAlmostEqual(i2c_fl._aggregate([7.0, 7.2, 7.4]), 7.2)

    def test_rejet_spike_haut(self):
        # 5 echantillons dont un spike : min et max retires, moyenne du reste.
        vals = [7.1, 7.2, 7.3, 7.2, 99.0]
        self.assertAlmostEqual(i2c_fl._aggregate(vals), (7.2 + 7.2 + 7.3) / 3)

    def test_rejet_spike_bas(self):
        vals = [7.1, 7.2, 7.3, 7.2, -50.0]
        # tri: [-50, 7.1, 7.2, 7.2, 7.3] -> retire -50 et 7.3 -> [7.1, 7.2, 7.2]
        self.assertAlmostEqual(i2c_fl._aggregate(vals), (7.1 + 7.2 + 7.2) / 3)

    def test_ignore_none_dans_echantillon(self):
        self.assertAlmostEqual(i2c_fl._aggregate([7.2, None, 7.2]), 7.2)


class TestInRange(unittest.TestCase):
    def test_dans_plage(self):
        self.assertTrue(i2c_fl._in_range(7.2, i2c_fl._PH_RANGE))
        self.assertTrue(i2c_fl._in_range(25.0, i2c_fl._TEMP_RANGE))

    def test_bornes_incluses(self):
        self.assertTrue(i2c_fl._in_range(0.0, i2c_fl._PH_RANGE))
        self.assertTrue(i2c_fl._in_range(14.0, i2c_fl._PH_RANGE))

    def test_hors_plage(self):
        self.assertFalse(i2c_fl._in_range(-1.0, i2c_fl._PH_RANGE))
        self.assertFalse(i2c_fl._in_range(99.0, i2c_fl._TEMP_RANGE))

    def test_none(self):
        self.assertFalse(i2c_fl._in_range(None, i2c_fl._PH_RANGE))


class TestShouldSendToHC3(unittest.TestCase):
    def test_premier_envoi_toujours_autorise(self):
        self.assertTrue(i2c_fl._should_send_to_hc3(27.0, None, 0.25))

    def test_variation_insuffisante_bloquee(self):
        self.assertFalse(i2c_fl._should_send_to_hc3(27.10, 27.0, 0.25))

    def test_variation_egale_au_seuil_autorisee(self):
        self.assertTrue(i2c_fl._should_send_to_hc3(27.25, 27.0, 0.25))

    def test_variation_negative_suffisante_autorisee(self):
        self.assertTrue(i2c_fl._should_send_to_hc3(26.5, 27.0, 0.25))

    def test_calibree_none_bloquee(self):
        self.assertFalse(i2c_fl._should_send_to_hc3(None, 27.0, 0.25))


class TestLoadEtalonnage(unittest.TestCase):
    def setUp(self):
        self._saved = {
            k: os.environ.get(k)
            for k in ("I2C_FL_CAL_PH", "I2C_FL_CAL_TIN", "I2C_FL_CAL_TOUT")
        }
        for k in self._saved:
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_defauts(self):
        self.assertEqual(i2c_fl._load_etalonnage(), [-3.551, -1.82, 1.03])

    def test_surcharge_env(self):
        os.environ["I2C_FL_CAL_PH"] = "-3.0"
        os.environ["I2C_FL_CAL_TOUT"] = "2.5"
        self.assertEqual(i2c_fl._load_etalonnage(), [-3.0, -1.82, 2.5])

    def test_valeur_invalide_conserve_defaut(self):
        os.environ["I2C_FL_CAL_TIN"] = "abc"
        self.assertEqual(i2c_fl._load_etalonnage(), [-3.551, -1.82, 1.03])


class _FakeDev:
    def __init__(self, moduletype, address, name=""):
        self.moduletype = moduletype
        self.address = address
        self._name = name

    def get_device_info(self):
        return f"{self.moduletype} {self.address}".strip()


class TestOrderDevices(unittest.TestCase):
    def test_ph_identifie_par_type(self):
        # pH n'est pas en premier dans la liste I2C.
        rtd_a = _FakeDev("RTD", 100)
        rtd_b = _FakeDev("RTD", 102)
        ph = _FakeDev("pH", 63)
        ordered = i2c_fl._order_devices([rtd_a, ph, rtd_b])
        self.assertIs(ordered[0], ph)

    def test_temperatures_triees_par_adresse(self):
        rtd_haut = _FakeDev("RTD", 102)
        rtd_bas = _FakeDev("RTD", 100)
        ph = _FakeDev("pH", 63)
        ordered = i2c_fl._order_devices([ph, rtd_haut, rtd_bas])
        self.assertEqual([d.address for d in ordered], [63, 100, 102])

    def test_sans_ph_conserve_ordre(self):
        rtd_a = _FakeDev("RTD", 100)
        rtd_b = _FakeDev("RTD", 102)
        ordered = i2c_fl._order_devices([rtd_a, rtd_b])
        self.assertEqual(ordered, [rtd_a, rtd_b])


class _FakeResponse:
    def __init__(self, status_code, text=""):
        self.status_code = status_code
        self.text = text


class _FakeSession:
    def __init__(self, response=None, exc=None):
        self._response = response
        self._exc = exc
        self.calls = 0

    def put(self, *args, **kwargs):
        self.calls += 1
        if self._exc is not None:
            raise self._exc
        return self._response


class TestSendHC3(unittest.TestCase):
    def setUp(self):
        self._saved_session = i2c_fl._HC3_SESSION
        self._saved_env = {
            k: os.environ.get(k) for k in ("HC3_HOST", "HC3_USERNAME", "HC3_PASSWORD")
        }
        os.environ["HC3_HOST"] = "127.0.0.1"
        os.environ["HC3_USERNAME"] = "u"
        os.environ["HC3_PASSWORD"] = "p"

    def tearDown(self):
        i2c_fl._HC3_SESSION = self._saved_session
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_succes_applique_offset(self):
        i2c_fl._HC3_SESSION = _FakeSession(response=_FakeResponse(200))
        res = i2c_fl.send_HC3("sensorPH", "10.5", -3.5)
        self.assertEqual(res.status, "OK")
        self.assertAlmostEqual(res.value, 7.0)

    def test_valeur_non_numerique(self):
        i2c_fl._HC3_SESSION = _FakeSession(response=_FakeResponse(200))
        res = i2c_fl.send_HC3("sensorPH", "abc", 0)
        self.assertEqual(res.status, "ECHEC")
        self.assertIsNone(res.value)

    def test_erreur_4xx_pas_de_retry(self):
        session = _FakeSession(response=_FakeResponse(404, "not found"))
        i2c_fl._HC3_SESSION = session
        res = i2c_fl.send_HC3("sensorPH", "7.0", 0)
        self.assertEqual(res.status, "ECHEC")
        self.assertEqual(session.calls, 1)  # pas de retry sur 4xx


if __name__ == "__main__":
    unittest.main()
