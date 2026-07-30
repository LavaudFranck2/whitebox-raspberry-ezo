--[[
Quick App "i2c-fl Dashboard" pour Fibaro HC3.

Installation :
1. Dans l'interface HC3 : Panneau de configuration > Appareils > "+" (Ajouter
   un appareil) > Autre appareil > Nouveau Quick App.
2. Donnez-lui un nom (ex: "i2c-fl Dashboard") et un type, ex.
   com.fibaro.multilevelSensor (peu importe, l'UI ci-dessous est personnalisee).
3. Une fois le device cree, ouvrez son onglet "Code Quick App" et remplacez
   tout le contenu du fichier "main" par l'integralite de ce fichier.
4. Sauvegardez : les labels/boutons doivent apparaitre automatiquement dans
   l'onglet "Interface" du device (genere depuis les directives --%%u: ci-dessous).
5. Redemarrez le Quick App (bouton "Restart Quick App").

Ce dashboard ne fait qu'afficher/modifier les variables globales HC3 deja
utilisees par i2c-FL.py (aucune dependance reseau vers le Raspberry Pi).
--]]

--%%name="i2c-fl Dashboard"
--%%type="com.fibaro.multilevelSensor"
--%%u:{label="lblSensorsTitle", text="--- Mesures (lecture seule) ---"}
--%%u:{button="lblPh", text="pH : --"}
--%%u:{button="lblTin", text="Tin : -- °C"}
--%%u:{button="lblTout", text="Tout : -- °C"}
--%%u:{label="lblCalTitle", text="--- Etalonnage global (unique, PH/Tin/Tout) ---"}
--%%u:{label="lblCalPh", text="Offset pH : --"}
--%%u:[{button="btnPhMinus", text="pH -0.05", onReleased="phMinus"},{button="btnPhPlus", text="pH +0.05", onReleased="phPlus"}]
--%%u:{label="lblCalTin", text="Offset Tin : --"}
--%%u:[{button="btnTinMinus", text="Tin -0.1", onReleased="tinMinus"},{button="btnTinPlus", text="Tin +0.1", onReleased="tinPlus"}]
--%%u:{label="lblCalTout", text="Offset Tout : --"}
--%%u:[{button="btnToutMinus", text="Tout -0.1", onReleased="toutMinus"},{button="btnToutPlus", text="Tout +0.1", onReleased="toutPlus"}]
--%%u:{label="lblRecalTitle", text="--- Re-etalonnage de Tout ---"}
--%%u:{label="lblRecalType", text="Dernier re-etalonnage : --"}
--%%u:{label="lblNightWindow", text="Fenetre auto nocturne : --"}
--%%u:{label="lblRecalAuto", text="Re-etalonnage auto nocturne : --"}
--%%u:[{button="btnToggleRecalAuto", text="Auto: ON/OFF", onReleased="toggleRecalAuto"},{button="btnRecal", text="Re-etalonner maintenant (manuel)", onReleased="triggerRecal"}]
--%%u:{label="lblAlertTitle", text="--- Alertes (bouton = active/desactive) ---"}
--%%u:{label="lblAlertCaptor", text="Panne capteur : --"}
--%%u:{button="btnToggleCaptor", text="Alerte Capteur: ON/OFF", onReleased="toggleCaptor"}
--%%u:{label="lblAlertDelta", text="Ecart Tin/Tout : --"}
--%%u:{button="btnToggleDelta", text="Alerte Ecart: ON/OFF", onReleased="toggleDelta"}
--%%u:{label="lblAlertPh", text="pH hors plage : --"}
--%%u:{button="btnTogglePh", text="Alerte pH: ON/OFF", onReleased="togglePh"}
--%%u:{label="lblAlertRecal", text="Derive recalibrage : --"}
--%%u:{button="btnToggleRecal", text="Alerte Recalib: ON/OFF", onReleased="toggleRecal"}
--%%u:{button="btnRefresh", text="Rafraichir maintenant", onReleased="refresh"}

-- Noms des variables globales HC3 utilisees par i2c-FL.py (doivent
-- correspondre a /etc/default/i2c-fl sur le Raspberry Pi).
local VAR_SENSOR_PH = "sensorPH"
local VAR_SENSOR_TIN = "sensorTin"
local VAR_SENSOR_TOUT = "sensorTout"
local VAR_CAL_PH = "HC3_CAL_PH_VAR"
local VAR_CAL_TIN = "HC3_CAL_TIN_VAR"
local VAR_CAL_TOUT = "HC3_CAL_TOUT_VAR"
local VAR_RECAL_TYPE = "HC3_RECAL_TYPE_VAR"
local VAR_RECAL_NIGHT_START = "HC3_RECAL_NIGHT_START_VAR"
local VAR_RECAL_NIGHT_END = "HC3_RECAL_NIGHT_END_VAR"
local VAR_MANUAL_RECAL = "PoolRecalManuel"
local VAR_ALERT_CAPTOR = "HC3_ALERT_VAR"
local VAR_ALERT_DELTA = "HC3_DELTA_ALERT_VAR"
local VAR_ALERT_PH = "HC3_PH_ALERT_VAR"
local VAR_ALERT_RECAL = "HC3_RECAL_ISSUE_VAR"
local VAR_ENABLE_CAPTOR = "HC3_ALERT_ENABLE_CAPTOR_VAR"
local VAR_ENABLE_DELTA = "HC3_ALERT_ENABLE_DELTA_VAR"
local VAR_ENABLE_PH = "HC3_ALERT_ENABLE_PH_VAR"
local VAR_ENABLE_RECAL = "HC3_ALERT_ENABLE_RECAL_VAR"
local VAR_ENABLE_RECAL_AUTO = "HC3_RECAL_AUTO_ENABLE_VAR"

local REFRESH_MS = 15000

function QuickApp:readVar(name)
  local ok, data = pcall(function() return api.get("/globalVariables/" .. name) end)
  if ok and data then
    return data.value
  end
  return nil
end

function QuickApp:writeVar(name, value)
  api.put("/globalVariables/" .. name, { value = tostring(value) })
end

function QuickApp:readNumber(name, default)
  local v = self:readVar(name)
  local n = v and tonumber(v)
  if n then return n end
  return default
end

function QuickApp:onOff(name)
  local v = self:readVar(name)
  if v == nil then return "ACTIVE" end
  local low = tostring(v):lower()
  if low == "0" or low == "false" or low == "off" then return "DESACTIVE" end
  return "ACTIVE"
end

function QuickApp:toggleEnable(name)
  local current = self:onOff(name)
  self:writeVar(name, current == "ACTIVE" and "0" or "1")
  self:refresh()
end

function QuickApp:refresh()
  self:updateView("lblPh", "text", "pH : " .. tostring(self:readVar(VAR_SENSOR_PH) or "--"))
  self:updateView("lblTin", "text", "Tin : " .. tostring(self:readVar(VAR_SENSOR_TIN) or "--") .. " °C")
  self:updateView("lblTout", "text", "Tout : " .. tostring(self:readVar(VAR_SENSOR_TOUT) or "--") .. " °C")

  self:updateView("lblCalPh", "text", "Offset pH : " .. string.format("%.3f", self:readNumber(VAR_CAL_PH, 0)))
  self:updateView("lblCalTin", "text", "Offset Tin : " .. string.format("%.3f", self:readNumber(VAR_CAL_TIN, 0)) .. " °C")
  self:updateView("lblCalTout", "text", "Offset Tout : " .. string.format("%.3f", self:readNumber(VAR_CAL_TOUT, 0)) .. " °C")

  self:updateView("lblRecalType", "text", "Dernier re-etalonnage : " .. tostring(self:readVar(VAR_RECAL_TYPE) or "AUCUN"))
  self:updateView(
    "lblNightWindow",
    "text",
    "Fenetre auto nocturne : " .. tostring(self:readVar(VAR_RECAL_NIGHT_START) or "--") ..
      " - " .. tostring(self:readVar(VAR_RECAL_NIGHT_END) or "--")
  )
  self:updateView("lblRecalAuto", "text", "Re-etalonnage auto nocturne : " .. self:onOff(VAR_ENABLE_RECAL_AUTO))
  self:updateView("btnToggleRecalAuto", "text",
    "Auto: " .. self:onOff(VAR_ENABLE_RECAL_AUTO) .. " (cliquer pour " ..
      (self:onOff(VAR_ENABLE_RECAL_AUTO) == "ACTIVE" and "desactiver" or "activer") .. ")")

  self:updateView("lblAlertCaptor", "text", "Panne capteur : " .. self:onOff(VAR_ENABLE_CAPTOR) ..
    " (" .. (self:readVar(VAR_ALERT_CAPTOR) == "1" and "EN ALERTE" or "ok") .. ")")
  self:updateView("lblAlertDelta", "text", "Ecart Tin/Tout : " .. self:onOff(VAR_ENABLE_DELTA) ..
    " (" .. (self:readVar(VAR_ALERT_DELTA) == "1" and "EN ALERTE" or "ok") .. ")")
  self:updateView("lblAlertPh", "text", "pH hors plage : " .. self:onOff(VAR_ENABLE_PH) ..
    " (" .. (self:readVar(VAR_ALERT_PH) == "1" and "EN ALERTE" or "ok") .. ")")
  self:updateView("lblAlertRecal", "text", "Derive recalibrage : " .. self:onOff(VAR_ENABLE_RECAL) ..
    " (" .. (self:readVar(VAR_ALERT_RECAL) == "1" and "EN ALERTE" or "ok") .. ")")

  -- Le texte des boutons nomme l'alerte et l'action (clic = bascule vers l'etat oppose).
  self:updateView("btnToggleCaptor", "text",
    "Alerte Capteur: " .. self:onOff(VAR_ENABLE_CAPTOR) .. " (cliquer pour " ..
      (self:onOff(VAR_ENABLE_CAPTOR) == "ACTIVE" and "desactiver" or "activer") .. ")")
  self:updateView("btnToggleDelta", "text",
    "Alerte Ecart: " .. self:onOff(VAR_ENABLE_DELTA) .. " (cliquer pour " ..
      (self:onOff(VAR_ENABLE_DELTA) == "ACTIVE" and "desactiver" or "activer") .. ")")
  self:updateView("btnTogglePh", "text",
    "Alerte pH: " .. self:onOff(VAR_ENABLE_PH) .. " (cliquer pour " ..
      (self:onOff(VAR_ENABLE_PH) == "ACTIVE" and "desactiver" or "activer") .. ")")
  self:updateView("btnToggleRecal", "text",
    "Alerte Recalib: " .. self:onOff(VAR_ENABLE_RECAL) .. " (cliquer pour " ..
      (self:onOff(VAR_ENABLE_RECAL) == "ACTIVE" and "desactiver" or "activer") .. ")")

  fibaro.setTimeout(REFRESH_MS, function() self:refresh() end)
end

function QuickApp:onInit()
  self:debug("i2c-fl Dashboard demarre")
  self:refresh()
end

function QuickApp:triggerRecal()
  self:writeVar(VAR_MANUAL_RECAL, "1")
  self:refresh()
end

function QuickApp:toggleCaptor() self:toggleEnable(VAR_ENABLE_CAPTOR) end
function QuickApp:toggleDelta() self:toggleEnable(VAR_ENABLE_DELTA) end
function QuickApp:togglePh() self:toggleEnable(VAR_ENABLE_PH) end
function QuickApp:toggleRecal() self:toggleEnable(VAR_ENABLE_RECAL) end
function QuickApp:toggleRecalAuto() self:toggleEnable(VAR_ENABLE_RECAL_AUTO) end

function QuickApp:phMinus() self:writeVar(VAR_CAL_PH, string.format("%.4f", self:readNumber(VAR_CAL_PH, 0) - 0.05)); self:refresh() end
function QuickApp:phPlus() self:writeVar(VAR_CAL_PH, string.format("%.4f", self:readNumber(VAR_CAL_PH, 0) + 0.05)); self:refresh() end
function QuickApp:tinMinus() self:writeVar(VAR_CAL_TIN, string.format("%.4f", self:readNumber(VAR_CAL_TIN, 0) - 0.1)); self:refresh() end
function QuickApp:tinPlus() self:writeVar(VAR_CAL_TIN, string.format("%.4f", self:readNumber(VAR_CAL_TIN, 0) + 0.1)); self:refresh() end
function QuickApp:toutMinus() self:writeVar(VAR_CAL_TOUT, string.format("%.4f", self:readNumber(VAR_CAL_TOUT, 0) - 0.1)); self:refresh() end
function QuickApp:toutPlus() self:writeVar(VAR_CAL_TOUT, string.format("%.4f", self:readNumber(VAR_CAL_TOUT, 0) + 0.1)); self:refresh() end
