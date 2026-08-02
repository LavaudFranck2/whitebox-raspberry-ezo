--[[
Sauvegarde/versionnement de 3 Quick Apps HC3 existants (crees le 2026-07-20,
non geres par ce depot jusqu'ici) qui miroitent les variables globales
sensorTin/sensorTout/sensorPH (publiees par i2c-FL.py) sur des devices HC3
natifs (rafraichissement toutes les 30s) :
  - Sonde Tin  (device id 684, com.fibaro.temperatureSensor)
  - Sonde Tout (device id 685, com.fibaro.temperatureSensor)
  - Sonde PH   (device id 687, com.fibaro.genericDevice)

Tin/Tout exposent aussi la propriete "value" (historique/graphique natif
HC3). Sonde PH ne le fait pas : son type "genericDevice" ne supporte pas
cette propriete (teste le 2026-08-02 via updateProperty("value", ph),
silencieusement ignore par HC3 -> reverti). Pour avoir un historique natif
du pH il faudrait recreer ce device en type com.fibaro.multilevelSensor
(perte de l'historique/ID actuel, non fait sans confirmation explicite).

Redeploiement d'un fichier "main" :
  PUT /api/quickApp/<id>/files/main {name, isMain, isOpen, content}
  POST /api/plugins/restart {"deviceId": <id>}
--]]

-- ============================================================
-- Sonde Tin (device 684)
-- ============================================================
-- Quick App HC3 : affichage de la température intérieure

local NOM_VARIABLE = "sensorTin"
local ID_LABEL = "label_Tin"

-- Rafraîchissement toutes les 30 secondes
local RAFRAICHISSEMENT_MS = 30 * 1000

function QuickApp:onInit()
    self:debug("Initialisation de la Quick App Tin")

    self:rafraichirTemperature()

    self.timerRafraichissement = setInterval(function()
        self:rafraichirTemperature()
    end, RAFRAICHISSEMENT_MS)
end

function QuickApp:rafraichirTemperature()
    local valeur = fibaro.getGlobalVariable(NOM_VARIABLE)
    local temperature = tonumber(valeur)

    if temperature == nil then
        self:error(
            "La variable globale '" ..
            NOM_VARIABLE ..
            "' ne contient pas une valeur numérique : " ..
            tostring(valeur)
        )

        self:updateView(
            ID_LABEL,
            "text",
            "Tin : indisponible"
        )

        return
    end

    local texte = string.format("%.2f °C", temperature)

    self:debug("Température Tin : " .. texte)

    self:updateView(
        ID_LABEL,
        "text",
        texte
    )

    -- Comme cette Quick App est de type capteur de température,
    -- on met également à jour sa valeur principale.
    self:updateProperty("value", {
        value = temperature,
        unit = "C"
    })
end
-- ============================================================
-- Sonde Tout (device 685)
-- ============================================================
-- Quick App HC3 : affichage de la température intérieure

local NOM_VARIABLE = "sensorTout"
local ID_LABEL = "label_Tout"

-- Rafraîchissement toutes les 30 secondes
local RAFRAICHISSEMENT_MS = 30 * 1000

function QuickApp:onInit()
    self:debug("Initialisation de la Quick App Tout")

    self:rafraichirTemperature()

    self.timerRafraichissement = setInterval(function()
        self:rafraichirTemperature()
    end, RAFRAICHISSEMENT_MS)
end

function QuickApp:rafraichirTemperature()
    local valeur = fibaro.getGlobalVariable(NOM_VARIABLE)
    local temperature = tonumber(valeur)

    if temperature == nil then
        self:error(
            "La variable globale '" ..
            NOM_VARIABLE ..
            "' ne contient pas une valeur numérique : " ..
            tostring(valeur)
        )

        self:updateView(
            ID_LABEL,
            "text",
            "Tin : indisponible"
        )

        return
    end

    local texte = string.format("%.2f °C", temperature)

    self:debug("Température Tout : " .. texte)

    self:updateView(
        ID_LABEL,
        "text",
        texte
    )

    -- Comme cette Quick App est de type capteur de température,
    -- on met également à jour sa valeur principale.
    self:updateProperty("value", {
        value = temperature,
        unit = "C"
    })
end
-- ============================================================
-- Sonde PH (device 687)
-- ============================================================
-- Quick App HC3 : affichage du pH de la piscine

local NOM_VARIABLE = "sensorPH"
local ID_LABEL = "label_PH"

-- Rafraîchissement toutes les 30 secondes
local RAFRAICHISSEMENT_MS = 30 * 1000

function QuickApp:onInit()
    self:debug("Initialisation de la Quick App pH")

    self:rafraichirPH()

    self.timerRafraichissement = setInterval(function()
        self:rafraichirPH()
    end, RAFRAICHISSEMENT_MS)
end

function QuickApp:rafraichirPH()
    local valeur = fibaro.getGlobalVariable(NOM_VARIABLE)
    local ph = tonumber(valeur)

    if ph == nil then
        self:error(
            "La variable globale '" ..
            NOM_VARIABLE ..
            "' ne contient pas une valeur numérique : " ..
            tostring(valeur)
        )

        self:updateView(
            ID_LABEL,
            "text",
            "pH : indisponible"
        )

        return
    end

    local texte = string.format("%.2f", ph)

    self:debug("Valeur du pH : " .. texte)

    self:updateView(
        ID_LABEL,
        "text",
        "pH : " .. texte
    )
end