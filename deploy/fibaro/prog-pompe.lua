--[[
Quick App HC3 "Prog. POMPE" (device id 683 au 2026-08-02).

Sauvegarde/versionnement du code de ce QuickApp existant (cree le
2026-07-20, non gere par ce depot jusqu'ici). Il pilote la pompe de
filtration (device 273) selon un planning base sur sensorTin (creneau
nocturne 00:00 -> duree calculee, + 3 creneaux fixes) et le mode choisi
via la variable globale EtatPompe (Marche automatique / Marche continue /
Arret).

Pour redeployer apres modification :
  PUT /api/quickApp/683/files/main {name, isMain, isOpen, content}
  POST /api/plugins/restart {"deviceId": 683}

2026-08-02 : ajout d'un garde-fou lisant HC3_ALERT_VAR (deja publie par
i2c-FL.py en cas de panne capteur) : si actif, la temperature sensorTin
est traitee comme indisponible (comme si elle etait non-numerique) pour
eviter de piloter la pompe sur une valeur potentiellement figee/obsolete
suite a un plantage de i2c-fl.service.
--]]

--[[
    QUICK APP HC3
    GESTION AUTOMATIQUE DE LA FILTRATION PISCINE

    MODES DISPONIBLES :
    - Marche automatique
    - Marche continue
    - Arrêt

    PROGRAMME AUTOMATIQUE :
    - 00:00 jusqu'à une heure calculée selon la température
    - 11:45 à 12:00
    - 17:45 à 18:00
    - 22:45 à 23:30

    DURÉE DU CRÉNEAU DE MINUIT :
    - durée = (température / 3,9) - 1 heure
    - durée minimale : 1 heure
    - durée maximale : 11 h 45

    VARIABLES GLOBALES NÉCESSAIRES :
    - EtatPompe
    - sensorTin
    - sensorPH
    - HeureH1
    - HeureM1
    - HeureH2
    - HeureM2

    VALEURS POSSIBLES DE EtatPompe :
    - Marche automatique
    - Marche continue
    - Arrêt

    ÉLÉMENTS DE L'INTERFACE :
    - labelMode
    - labelPompe
    - labelTemperature
    - labelProchainDepart
    - btnMarcheAuto
    - btnMarcheContinue
    - btnArret
]]

--------------------------------------------------
-- CONFIGURATION
--------------------------------------------------

local CONFIG = {

    --------------------------------------------------
    -- APPAREILS
    --------------------------------------------------

    appareils = {
        pompe = 273
    },

    --------------------------------------------------
    -- VARIABLES GLOBALES HC3
    --------------------------------------------------

    variables = {
        mode = "EtatPompe",
        temperature = "sensorTin",
        ph = "sensorPH",

        -- Variable d'alerte publiee par i2c-FL.py en cas de panne capteur
        -- (utilisee ici pour eviter de piloter la pompe sur une temperature
        -- potentiellement figee/obsolete).
        alerteCapteur = "HC3_ALERT_VAR",

        -- Ces variables enregistrent uniquement
        -- le créneau variable commençant à minuit.
        heureDebut = "HeureH1",
        minuteDebut = "HeureM1",
        heureFin = "HeureH2",
        minuteFin = "HeureM2"
    },

    --------------------------------------------------
    -- INTERFACE
    --------------------------------------------------

    vues = {
        mode = "labelMode",
        pompe = "labelPompe",
        mesures = "labelTemperature",
        creneau = "labelProchainDepart"
    },

    --------------------------------------------------
    -- FRÉQUENCE DE CONTRÔLE
    --------------------------------------------------

    rafraichissementMs = 15 * 1000,

    --------------------------------------------------
    -- CALCUL DU CRÉNEAU DE MINUIT
    --------------------------------------------------

    calculNocturne = {
        diviseurTemperature = 3.9,
        retraitHeures = 1,

        -- Durée minimale : une heure.
        dureeMinimumMinutes = 60,

        -- Le créneau de minuit ne doit pas dépasser
        -- le premier créneau fixe de 11:45.
        dureeMaximumMinutes = 11 * 60 + 45
    },

    --------------------------------------------------
    -- CRÉNEAUX FIXES
    --------------------------------------------------

    creneauxFixes = {

        {
            nom = "Créneau de midi",
            debutHeure = 11,
            debutMinute = 45,
            finHeure = 12,
            finMinute = 0
        },

        {
            nom = "Créneau de fin de journée",
            debutHeure = 17,
            debutMinute = 45,
            finHeure = 18,
            finMinute = 0
        },

        {
            nom = "Créneau du soir",
            debutHeure = 22,
            debutMinute = 45,
            finHeure = 23,
            finMinute = 30
        }
    }
}

--------------------------------------------------
-- OUTILS GÉNÉRAUX
--------------------------------------------------

local function formatHeure(heure, minute)

    heure = tonumber(heure)
    minute = tonumber(minute)

    if heure == nil or minute == nil then
        return "--:--"
    end

    heure = math.floor(heure) % 24
    minute = math.floor(minute) % 60

    return string.format(
        "%02d:%02d",
        heure,
        minute
    )
end

local function horaireEnMinutes(heure, minute)

    heure = tonumber(heure)
    minute = tonumber(minute)

    if heure == nil or minute == nil then
        return nil
    end

    return heure * 60 + minute
end

local function minutesVersHoraire(minutes)

    minutes = tonumber(minutes)

    if minutes == nil then
        return nil, nil
    end

    minutes =
        math.floor(minutes)
        % (24 * 60)

    local heure =
        math.floor(minutes / 60)

    local minute =
        minutes % 60

    return heure, minute
end

local function heureActuelleEnMinutes()

    local maintenant =
        os.date("*t")

    return maintenant.hour * 60
        + maintenant.min
end

local function valeurVersBooleen(valeur)

    if valeur == true or valeur == 1 then
        return true
    end

    if valeur == false or valeur == 0 then
        return false
    end

    if type(valeur) == "string" then

        local texte =
            string.lower(valeur)

        if texte == "1"
            or texte == "true"
            or texte == "on"
            or texte == "yes"
            or texte == "oui" then

            return true
        end

        if texte == "0"
            or texte == "false"
            or texte == "off"
            or texte == "no"
            or texte == "non" then

            return false
        end
    end

    return false
end

local function estDansCreneau(
    maintenant,
    debut,
    fin
)

    if maintenant == nil
        or debut == nil
        or fin == nil then

        return false
    end

    -- Créneau situé dans la même journée.
    if debut < fin then

        return maintenant >= debut
            and maintenant < fin
    end

    -- Créneau traversant minuit.
    if debut > fin then

        return maintenant >= debut
            or maintenant < fin
    end

    -- Début égal à fin :
    -- créneau considéré comme désactivé.
    return false
end

local function formaterDuree(minutes)

    minutes = tonumber(minutes)

    if minutes == nil then
        return "indisponible"
    end

    minutes = math.floor(minutes)

    if minutes < 60 then

        return tostring(minutes)
            .. " min"
    end

    local heures =
        math.floor(minutes / 60)

    local minutesRestantes =
        minutes % 60

    if minutesRestantes == 0 then

        return tostring(heures)
            .. " h"
    end

    return string.format(
        "%d h %02d",
        heures,
        minutesRestantes
    )
end

--------------------------------------------------
-- INITIALISATION
--------------------------------------------------

function QuickApp:onInit()

    self:debug(
        "Initialisation de la Quick App filtration piscine"
    )

    self.cacheAffichage = {}

    self.dernierLogCalcul = nil
    self.dernierLogCommande = nil
    self.dernierAvertissementEtat = nil
    self.dernierAvertissementTemperature = nil

    self:rafraichirTout()

    self.timerPrincipal =
        setInterval(function()

            local succes, erreur =
                pcall(function()
                    self:rafraichirTout()
                end)

            if not succes then

                self:error(
                    "Erreur durant le contrôle automatique : "
                    .. tostring(erreur)
                )
            end

        end, CONFIG.rafraichissementMs)
end

--------------------------------------------------
-- LECTURE D'UNE VARIABLE GLOBALE
--------------------------------------------------

function QuickApp:lireVariableGlobale(nom)

    local succes, valeur =
        pcall(function()

            return select(
                1,
                fibaro.getGlobalVariable(nom)
            )
        end)

    if not succes then

        self:error(
            "Impossible de lire la variable "
            .. tostring(nom)
            .. " : "
            .. tostring(valeur)
        )

        return nil
    end

    if valeur == nil or valeur == "" then
        return nil
    end

    return tostring(valeur)
end

--------------------------------------------------
-- ÉCRITURE D'UNE VARIABLE GLOBALE
--------------------------------------------------

function QuickApp:ecrireVariableGlobale(
    nom,
    valeur
)

    valeur = tostring(valeur)

    local valeurActuelle =
        self:lireVariableGlobale(nom)

    -- Évite les écritures inutiles.
    if valeurActuelle == valeur then
        return true
    end

    local succes, erreur =
        pcall(function()

            fibaro.setGlobalVariable(
                nom,
                valeur
            )
        end)

    if not succes then

        self:error(
            "Impossible d'écrire la variable "
            .. tostring(nom)
            .. " : "
            .. tostring(erreur)
        )

        return false
    end

    return true
end

--------------------------------------------------
-- MISE À JOUR DE L'INTERFACE
--------------------------------------------------

function QuickApp:mettreAJourVue(
    element,
    texte
)

    texte = tostring(texte or "")

    if self.cacheAffichage[element] == texte then
        return
    end

    local succes, erreur =
        pcall(function()

            self:updateView(
                element,
                "text",
                texte
            )
        end)

    if succes then

        self.cacheAffichage[element] =
            texte

    else

        self:error(
            "Impossible de mettre à jour "
            .. tostring(element)
            .. " : "
            .. tostring(erreur)
        )
    end
end

--------------------------------------------------
-- LECTURE DE L'ÉTAT RÉEL DE LA POMPE
--------------------------------------------------

function QuickApp:lireEtatPompe()

    local succes, valeur =
        pcall(function()

            return fibaro.getValue(
                CONFIG.appareils.pompe,
                "value"
            )
        end)

    if not succes then

        self:error(
            "Impossible de lire l'état de la pompe : "
            .. tostring(valeur)
        )

        return nil
    end

    return valeurVersBooleen(valeur)
end

--------------------------------------------------
-- COMMANDE DE LA POMPE
--------------------------------------------------

function QuickApp:commanderPompe(
    activation,
    origine,
    etatConnu
)

    local etatActuel = etatConnu

    if etatActuel == nil then
        etatActuel = self:lireEtatPompe()
    end

    if etatActuel == nil then
        return false
    end

    -- La pompe est déjà dans l'état attendu.
    if etatActuel == activation then
        return true
    end

    local action =
        activation
        and "turnOn"
        or "turnOff"

    local succes, erreur =
        pcall(function()

            fibaro.call(
                CONFIG.appareils.pompe,
                action
            )
        end)

    if not succes then

        self:error(
            "Échec de la commande "
            .. tostring(action)
            .. " : "
            .. tostring(erreur)
        )

        return false
    end

    local cleLog =
        tostring(activation)
        .. "-"
        .. tostring(origine)

    if self.dernierLogCommande
        ~= cleLog then

        self:debug(
            (
                activation
                and "Filtration activée"
                or "Filtration arrêtée"
            )
            .. " — "
            .. tostring(origine)
        )

        self.dernierLogCommande =
            cleLog
    end

    return true
end

--------------------------------------------------
-- CALCUL DE LA DURÉE DU CRÉNEAU DE MINUIT
--------------------------------------------------

function QuickApp:calculerDureeNocturneMinutes(
    temperature
)

    temperature = tonumber(temperature)

    if temperature == nil then
        return nil
    end

    local regles =
        CONFIG.calculNocturne

    --------------------------------------------------
    -- FORMULE :
    -- durée = (T / 3,9) - 1 heure
    --------------------------------------------------

    local dureeMinutes =
        math.ceil(
            (
                temperature
                / regles.diviseurTemperature
                - regles.retraitHeures
            ) * 60
        )

    --------------------------------------------------
    -- DURÉE MINIMALE : UNE HEURE
    --------------------------------------------------

    dureeMinutes =
        math.max(
            regles.dureeMinimumMinutes,
            dureeMinutes
        )

    --------------------------------------------------
    -- DURÉE MAXIMALE
    --------------------------------------------------

    dureeMinutes =
        math.min(
            regles.dureeMaximumMinutes,
            dureeMinutes
        )

    return math.floor(dureeMinutes)
end

--------------------------------------------------
-- CALCUL DU CRÉNEAU DE MINUIT
--------------------------------------------------

function QuickApp:calculerCreneauNocturne()

    -- Capteur en alerte (panne/absence de mesure recente cote i2c-FL.py) :
    -- on traite la temperature comme indisponible plutot que de piloter la
    -- pompe sur une valeur potentiellement figee depuis longtemps.
    local alerteCapteur =
        valeurVersBooleen(
            self:lireVariableGlobale(
                CONFIG.variables.alerteCapteur
            )
        )

    if alerteCapteur then

        if self.dernierAvertissementTemperature
            ~= "capteur_en_alerte" then

            self:warning(
                "Impossible de calculer le programme : "
                .. "capteur en alerte (HC3_ALERT_VAR), "
                .. "sensorTin potentiellement obsolete"
            )

            self.dernierAvertissementTemperature =
                "capteur_en_alerte"
        end

        return nil
    end

    local valeurTemperature =
        self:lireVariableGlobale(
            CONFIG.variables.temperature
        )

    local temperature =
        tonumber(valeurTemperature)

    if temperature == nil then

        if self.dernierAvertissementTemperature
            ~= "invalide" then

            self:warning(
                "Impossible de calculer le programme : "
                .. "température sensorTin invalide"
            )

            self.dernierAvertissementTemperature =
                "invalide"
        end

        return nil
    end

    self.dernierAvertissementTemperature = nil

    local dureeMinutes =
        self:calculerDureeNocturneMinutes(
            temperature
        )

    if dureeMinutes == nil then
        return nil
    end

    local debutMinutes = 0
    local finMinutes = dureeMinutes

    local heureFin,
          minuteFin =
        minutesVersHoraire(
            finMinutes
        )

    --------------------------------------------------
    -- ENREGISTREMENT DU CRÉNEAU NOCTURNE
    --------------------------------------------------

    self:ecrireVariableGlobale(
        CONFIG.variables.heureDebut,
        0
    )

    self:ecrireVariableGlobale(
        CONFIG.variables.minuteDebut,
        0
    )

    self:ecrireVariableGlobale(
        CONFIG.variables.heureFin,
        heureFin
    )

    self:ecrireVariableGlobale(
        CONFIG.variables.minuteFin,
        minuteFin
    )

    --------------------------------------------------
    -- LOG UNIQUEMENT SI LE RÉSULTAT CHANGE
    --------------------------------------------------

    local cleCalcul =
        tostring(dureeMinutes)
        .. "-"
        .. string.format("%.2f", temperature)

    if self.dernierLogCalcul
        ~= cleCalcul then

        self:debug(
            string.format(
                "Programme nocturne calculé : "
                .. "eau %.2f °C, durée %s, "
                .. "filtration de 00:00 à %02d:%02d",
                temperature,
                formaterDuree(dureeMinutes),
                heureFin,
                minuteFin
            )
        )

        self.dernierLogCalcul =
            cleCalcul
    end

    return {
        nom = "Créneau de minuit",

        temperature = temperature,
        dureeMinutes = dureeMinutes,

        debutMinutes = debutMinutes,
        finMinutes = finMinutes,

        heureDebut = 0,
        minuteDebut = 0,

        heureFin = heureFin,
        minuteFin = minuteFin
    }
end

--------------------------------------------------
-- CRÉNEAUX AUTOMATIQUES COMPLETS
--------------------------------------------------

function QuickApp:construireListeCreneaux(
    creneauNocturne
)

    local liste = {}

    if creneauNocturne ~= nil then

        table.insert(
            liste,
            {
                nom = creneauNocturne.nom,
                debut = creneauNocturne.debutMinutes,
                fin = creneauNocturne.finMinutes
            }
        )
    end

    for _, creneau in ipairs(
        CONFIG.creneauxFixes
    ) do

        table.insert(
            liste,
            {
                nom = creneau.nom,

                debut =
                    horaireEnMinutes(
                        creneau.debutHeure,
                        creneau.debutMinute
                    ),

                fin =
                    horaireEnMinutes(
                        creneau.finHeure,
                        creneau.finMinute
                    )
            }
        )
    end

    table.sort(
        liste,
        function(a, b)
            return a.debut < b.debut
        end
    )

    return liste
end

--------------------------------------------------
-- RECHERCHE DU CRÉNEAU ACTUEL
--------------------------------------------------

function QuickApp:obtenirCreneauActuel(
    listeCreneaux
)

    local maintenant =
        heureActuelleEnMinutes()

    for _, creneau in ipairs(
        listeCreneaux
    ) do

        if estDansCreneau(
            maintenant,
            creneau.debut,
            creneau.fin
        ) then

            return {
                actif = true,
                nom = creneau.nom,
                debut = creneau.debut,
                fin = creneau.fin
            }
        end
    end

    return {
        actif = false,
        nom = "Hors créneau automatique"
    }
end

--------------------------------------------------
-- RECHERCHE DU PROCHAIN CRÉNEAU
--------------------------------------------------

function QuickApp:obtenirProchainCreneau(
    listeCreneaux,
    creneauActuel
)

    local maintenant =
        heureActuelleEnMinutes()

    --------------------------------------------------
    -- SI UN CRÉNEAU EST ACTIF
    --------------------------------------------------

    if creneauActuel ~= nil
        and creneauActuel.actif then

        return {
            actifActuellement = true,
            nom = creneauActuel.nom,
            debut = creneauActuel.debut,
            fin = creneauActuel.fin
        }
    end

    --------------------------------------------------
    -- PREMIER CRÉNEAU À VENIR AUJOURD'HUI
    --------------------------------------------------

    for _, creneau in ipairs(
        listeCreneaux
    ) do

        if creneau.debut > maintenant then

            return {
                actifActuellement = false,
                demain = false,
                nom = creneau.nom,
                debut = creneau.debut,
                fin = creneau.fin
            }
        end
    end

    --------------------------------------------------
    -- PREMIER CRÉNEAU DU LENDEMAIN
    --------------------------------------------------

    if #listeCreneaux > 0 then

        local premier =
            listeCreneaux[1]

        return {
            actifActuellement = false,
            demain = true,
            nom = premier.nom,
            debut = premier.debut,
            fin = premier.fin
        }
    end

    return nil
end

--------------------------------------------------
-- TEXTE DU MODE RETENU
--------------------------------------------------

function QuickApp:obtenirTexteMode(mode)

    if mode == "Marche automatique" then
        return "Automatique"
    end

    if mode == "Marche continue" then
        return "Marche forcée"
    end

    if mode == "Arrêt" then
        return "Arrêt manuel"
    end

    if mode == nil then
        return "Indéterminé"
    end

    return tostring(mode)
end

--------------------------------------------------
-- APPLICATION DU MODE
--------------------------------------------------

function QuickApp:appliquerMode(
    mode,
    creneauActuel
)

    --------------------------------------------------
    -- ARRÊT MANUEL
    --------------------------------------------------

    if mode == "Arrêt" then

        self.dernierAvertissementEtat = nil

        self:commanderPompe(
            false,
            "arrêt manuel"
        )

        return
    end

    --------------------------------------------------
    -- MARCHE FORCÉE
    --------------------------------------------------

    if mode == "Marche continue" then

        self.dernierAvertissementEtat = nil

        self:commanderPompe(
            true,
            "marche forcée"
        )

        return
    end

    --------------------------------------------------
    -- MODE AUTOMATIQUE
    --------------------------------------------------

    if mode == "Marche automatique" then

        local etatAttendu =
            creneauActuel ~= nil
            and creneauActuel.actif == true

        local etatObserve =
            self:lireEtatPompe()

        if etatObserve == nil then
            return
        end

        --------------------------------------------------
        -- ÉTAT MODIFIÉ PAR UNE AUTRE COMMANDE
        --------------------------------------------------

        if etatObserve ~= etatAttendu then

            local cleAnomalie =
                tostring(etatObserve)
                .. "-"
                .. tostring(etatAttendu)
                .. "-"
                .. tostring(
                    creneauActuel
                    and creneauActuel.nom
                    or "inconnu"
                )

            if self.dernierAvertissementEtat
                ~= cleAnomalie then

                self:warning(
                    "État de filtration incorrect : "
                    .. (
                        etatObserve
                        and "pompe en marche"
                        or "pompe arrêtée"
                    )
                    .. ". État automatique rétabli : "
                    .. (
                        etatAttendu
                        and "marche"
                        or "arrêt"
                    )
                )

                self.dernierAvertissementEtat =
                    cleAnomalie
            end

        else

            self.dernierAvertissementEtat = nil
        end

        self:commanderPompe(
            etatAttendu,

            etatAttendu
                and creneauActuel.nom
                or "hors créneau automatique",

            etatObserve
        )

        return
    end

    --------------------------------------------------
    -- MODE INCONNU
    --------------------------------------------------

    self:warning(
        "Mode de fonctionnement inconnu : "
        .. tostring(mode)
        .. ". Arrêt de sécurité."
    )

    self:commanderPompe(
        false,
        "mode inconnu"
    )
end

--------------------------------------------------
-- AFFICHAGE DU MODE
--------------------------------------------------

function QuickApp:rafraichirMode(mode)

    self:mettreAJourVue(
        CONFIG.vues.mode,
        "Mode retenu : "
        .. self:obtenirTexteMode(mode)
    )
end

--------------------------------------------------
-- AFFICHAGE DE L'ÉTAT RÉEL
--------------------------------------------------

function QuickApp:rafraichirEtatPompe(
    mode,
    creneauActuel
)

    local etat =
        self:lireEtatPompe()

    local texte

    if etat == true then

        texte =
            "État réel : filtration en marche"

    elseif etat == false then

        texte =
            "État réel : filtration à l'arrêt"

    else

        texte =
            "État réel : indisponible"
    end

    if mode == "Marche automatique"
        and creneauActuel ~= nil then

        if creneauActuel.actif then

            texte =
                texte
                .. " — "
                .. creneauActuel.nom

        else

            texte =
                texte
                .. " — hors créneau"
        end
    end

    self:mettreAJourVue(
        CONFIG.vues.pompe,
        texte
    )
end

--------------------------------------------------
-- AFFICHAGE DES MESURES
--------------------------------------------------

function QuickApp:rafraichirMesures(
    creneauNocturne
)

    local temperature =
        tonumber(
            self:lireVariableGlobale(
                CONFIG.variables.temperature
            )
        )

    local ph =
        tonumber(
            self:lireVariableGlobale(
                CONFIG.variables.ph
            )
        )

    local texteTemperature =
        temperature
        and string.format(
            "%.1f °C",
            temperature
        )
        or "indisponible"

    local textePH =
        ph
        and string.format(
            "%.2f",
            ph
        )
        or "indisponible"

    local texteDuree =
        creneauNocturne
        and formaterDuree(
            creneauNocturne.dureeMinutes
        )
        or "indisponible"

    self:mettreAJourVue(
        CONFIG.vues.mesures,

        "Eau : "
        .. texteTemperature
        .. "  •  pH : "
        .. textePH
        .. "  •  Durée nocturne : "
        .. texteDuree
    )
end

--------------------------------------------------
-- AFFICHAGE DU PROGRAMME
--------------------------------------------------

function QuickApp:rafraichirProgramme(
    mode,
    creneauNocturne,
    prochainCreneau
)

    if creneauNocturne == nil then

        self:mettreAJourVue(
            CONFIG.vues.creneau,
            "Programme automatique indisponible"
        )

        return
    end

    local finNocturne =
        formatHeure(
            creneauNocturne.heureFin,
            creneauNocturne.minuteFin
        )

    local programme =
        "Programme : 00:00–"
        .. finNocturne
        .. " • 11:45–12:00"
        .. " • 17:45–18:00"
        .. " • 22:45–23:30"

    if mode == "Marche automatique"
        and prochainCreneau ~= nil then

        local heureDebut,
              minuteDebut =
            minutesVersHoraire(
                prochainCreneau.debut
            )

        local heureFin,
              minuteFin =
            minutesVersHoraire(
                prochainCreneau.fin
            )

        local debutFormate =
            formatHeure(
                heureDebut,
                minuteDebut
            )

        local finFormatee =
            formatHeure(
                heureFin,
                minuteFin
            )

        if prochainCreneau.actifActuellement then

            programme =
                programme
                .. " • Actif jusqu'à "
                .. finFormatee

        else

            programme =
                programme
                .. " • Prochain : "
                .. (
                    prochainCreneau.demain
                    and "demain "
                    or ""
                )
                .. debutFormate
                .. "–"
                .. finFormatee
        end
    end

    self:mettreAJourVue(
        CONFIG.vues.creneau,
        programme
    )
end

--------------------------------------------------
-- RAFRAÎCHISSEMENT COMPLET
--------------------------------------------------

function QuickApp:rafraichirTout()

    local mode =
        self:lireVariableGlobale(
            CONFIG.variables.mode
        )

    local creneauNocturne =
        self:calculerCreneauNocturne()

    local listeCreneaux =
        self:construireListeCreneaux(
            creneauNocturne
        )

    local creneauActuel =
        self:obtenirCreneauActuel(
            listeCreneaux
        )

    local prochainCreneau =
        self:obtenirProchainCreneau(
            listeCreneaux,
            creneauActuel
        )

    self:appliquerMode(
        mode,
        creneauActuel
    )

    self:rafraichirMode(
        mode
    )

    self:rafraichirEtatPompe(
        mode,
        creneauActuel
    )

    self:rafraichirMesures(
        creneauNocturne
    )

    self:rafraichirProgramme(
        mode,
        creneauNocturne,
        prochainCreneau
    )
end

--------------------------------------------------
-- RAFRAÎCHISSEMENT APRÈS COMMANDE
--------------------------------------------------

function QuickApp:rafraichirAvecDelai()

    self:rafraichirTout()

    setTimeout(function()

        local succes, erreur =
            pcall(function()
                self:rafraichirTout()
            end)

        if not succes then

            self:error(
                "Erreur après la commande : "
                .. tostring(erreur)
            )
        end

    end, 1000)
end

--------------------------------------------------
-- BOUTON : MODE AUTOMATIQUE
--------------------------------------------------

function QuickApp:btnMarcheAuto(event)

    self:debug(
        "Activation du mode automatique"
    )

    local succes =
        self:ecrireVariableGlobale(
            CONFIG.variables.mode,
            "Marche automatique"
        )

    if succes then

        self:debug(
            "Mode retenu : marche automatique"
        )
    end

    self:rafraichirAvecDelai()
end

--------------------------------------------------
-- BOUTON : MARCHE FORCÉE
--------------------------------------------------

function QuickApp:btnMarcheContinue(event)

    self:debug(
        "Activation de la marche forcée"
    )

    local succes =
        self:ecrireVariableGlobale(
            CONFIG.variables.mode,
            "Marche continue"
        )

    if succes then

        self:commanderPompe(
            true,
            "commande manuelle"
        )
    end

    self:rafraichirAvecDelai()
end

--------------------------------------------------
-- BOUTON : ARRÊT
--------------------------------------------------

function QuickApp:btnArret(event)

    self:debug(
        "Arrêt manuel de la filtration"
    )

    local succes =
        self:ecrireVariableGlobale(
            CONFIG.variables.mode,
            "Arrêt"
        )

    if succes then

        self:commanderPompe(
            false,
            "commande manuelle"
        )
    end

    self:rafraichirAvecDelai()
end