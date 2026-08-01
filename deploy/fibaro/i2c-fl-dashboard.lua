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
Les modifications faites ici sont prises en compte par i2c-FL.py au cycle de
mesure suivant (quasi immediat, cf. I2C_FL_HC3_CONFIG_REFRESH_S).
--]]

--%%name="i2c-fl Dashboard"
--%%type="com.fibaro.multilevelSensor"
--%%u:{label="lblSensorsTitle", text="📊 Mesures"}
--%%u:{label="lblSensors", text="💧 pH -- · 🌡️ Tin -- °C · 🌡️ Tout -- °C"}
--%%u:{label="lblCalTitle", text="🎯 Étalonnage (pH / Tin / Tout)"}
--%%u:{label="lblCalPh", text="pH : --"}
--%%u:[{button="btnPhMinus", text="-0.05", onReleased="phMinus"},{button="btnPhPlus", text="+0.05", onReleased="phPlus"}]
--%%u:{label="lblCalTin", text="Tin : --"}
--%%u:[{button="btnTinMinus", text="-0.1", onReleased="tinMinus"},{button="btnTinPlus", text="+0.1", onReleased="tinPlus"}]
--%%u:{label="lblCalTout", text="Tout : --"}
--%%u:[{button="btnToutMinus", text="-0.1", onReleased="toutMinus"},{button="btnToutPlus", text="+0.1", onReleased="toutPlus"}]
--%%u:{label="lblCalPhTarget", text="🎯 Cible recalage pH auto : --"}
--%%u:[{button="btnPhTargetMinus", text="-0.1", onReleased="phTargetMinus"},{button="btnPhTargetPlus", text="+0.1", onReleased="phTargetPlus"}]
--%%u:{label="lblRecalTitle", text="🌙 Re-étalonnage auto (Tout + pH)"}
--%%u:{label="lblRecalType", text="Dernier : --"}
--%%u:{label="lblNightWindow", text="Fenêtre nocturne : --"}
--%%u:{label="lblRecalAuto", text="Auto nocturne : --"}
--%%u:[{button="btnToggleRecalAuto", text="Activer/Désactiver", onReleased="toggleRecalAuto"},{button="btnRecal", text="🔧 Recaler maintenant", onReleased="triggerRecal"}]
--%%u:{label="lblRecalStable", text="Seuil stabilité Tin : --"}
--%%u:[{button="btnStableMinus", text="-0.05", onReleased="stableMinus"},{button="btnStablePlus", text="+0.05", onReleased="stablePlus"}]
--%%u:{label="lblThresholdTitle", text="⚠️ Seuils d'alerte"}
--%%u:{label="lblPhRange", text="Plage pH sûre : --"}
--%%u:[{button="btnPhMinMinus", text="min -0.1", onReleased="phMinMinus"},{button="btnPhMinPlus", text="min +0.1", onReleased="phMinPlus"},{button="btnPhMaxMinus", text="max -0.1", onReleased="phMaxMinus"},{button="btnPhMaxPlus", text="max +0.1", onReleased="phMaxPlus"}]
--%%u:{label="lblDeltaMax", text="Écart max Tin/Tout : --"}
--%%u:[{button="btnDeltaMaxMinus", text="-0.5", onReleased="deltaMaxMinus"},{button="btnDeltaMaxPlus", text="+0.5", onReleased="deltaMaxPlus"}]
--%%u:{label="lblRecalMaxDelta", text="Garde-fou correction max : --"}
--%%u:[{button="btnRecalMaxDeltaMinus", text="-0.5", onReleased="recalMaxDeltaMinus"},{button="btnRecalMaxDeltaPlus", text="+0.5", onReleased="recalMaxDeltaPlus"}]
--%%u:{label="lblAlertTitle", text="🚨 Alertes"}
--%%u:{label="lblNoAlerts", text="✅ Aucune alerte active"}
--%%u:[{label="lblAlertCaptorName", text="Panne capteur : --"},{button="btnToggleCaptor", text="--", onReleased="toggleCaptor"}]
--%%u:[{label="lblAlertDeltaName", text="Écart Tin/Tout : --"},{button="btnToggleDelta", text="--", onReleased="toggleDelta"}]
--%%u:[{label="lblAlertPhName", text="pH hors plage : --"},{button="btnTogglePh", text="--", onReleased="togglePh"}]
--%%u:[{label="lblAlertRecalName", text="Dérive recalibrage : --"},{button="btnToggleRecal", text="--", onReleased="toggleRecal"}]
--%%u:{label="lblAlertMailName", text="Emails de synthèse : --"}
--%%u:{button="btnRefresh", text="🔄 Rafraîchir", onReleased="refresh"}

-- Noms des variables globales HC3 utilisees par i2c-FL.py (doivent
-- correspondre a /etc/default/i2c-fl sur le Raspberry Pi).
local VAR_SENSOR_PH = "sensorPH"
local VAR_SENSOR_TIN = "sensorTin"
local VAR_SENSOR_TOUT = "sensorTout"
local VAR_CAL_PH = "HC3_CAL_PH_VAR"
local VAR_CAL_TIN = "HC3_CAL_TIN_VAR"
local VAR_CAL_TOUT = "HC3_CAL_TOUT_VAR"
local VAR_RECAL_PH_TARGET = "HC3_RECAL_PH_TARGET_VAR"
local VAR_RECAL_TYPE = "HC3_RECAL_TYPE_VAR"
local VAR_RECAL_NIGHT_START = "HC3_RECAL_NIGHT_START_VAR"
local VAR_RECAL_NIGHT_END = "HC3_RECAL_NIGHT_END_VAR"
local VAR_MANUAL_RECAL = "PoolRecalManuel"
local VAR_RECAL_STABLE = "HC3_RECAL_STABLE_VAR"
local VAR_PH_MIN = "HC3_PH_MIN_VAR"
local VAR_PH_MAX = "HC3_PH_MAX_VAR"
local VAR_DELTA_MAX = "HC3_DELTA_MAX_VAR"
local VAR_RECAL_MAX_DELTA = "HC3_RECAL_MAX_DELTA_VAR"
local VAR_ALERT_CAPTOR = "HC3_ALERT_VAR"
local VAR_ALERT_DELTA = "HC3_DELTA_ALERT_VAR"
local VAR_ALERT_PH = "HC3_PH_ALERT_VAR"
local VAR_ALERT_RECAL = "HC3_RECAL_ISSUE_VAR"
local VAR_ALERT_MAIL = "HC3_MAIL_ALERT_VAR"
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

function QuickApp:formatTemperature(name)
  local n = self:readNumber(name, nil)
  if n then return string.format("%.2f", n) .. " °C" end
  return "-- °C"
end

function QuickApp:formatNumber(name)
  local n = self:readNumber(name, nil)
  if n then return string.format("%.2f", n) end
  return "--"
end

function QuickApp:toggleEnable(name)
  local current = self:onOff(name)
  self:writeVar(name, current == "ACTIVE" and "0" or "1")
  self:refresh()
end

-- "✅ Active"/"⛔ Désactivée" pour une alerte : lisible d'un coup d'oeil.
function QuickApp:enableLabel(name)
  return self:onOff(name) == "ACTIVE" and "✅ Active" or "⛔ Désactivée"
end

function QuickApp:refresh()
  self:updateView("lblSensors", "text",
    "💧 pH " .. self:formatNumber(VAR_SENSOR_PH) ..
      " · 🌡️ Tin " .. self:formatTemperature(VAR_SENSOR_TIN) ..
      " · 🌡️ Tout " .. self:formatTemperature(VAR_SENSOR_TOUT))

  self:updateView("lblCalPh", "text", "pH : " .. string.format("%.3f", self:readNumber(VAR_CAL_PH, 0)))
  self:updateView("lblCalTin", "text", "Tin : " .. string.format("%.3f", self:readNumber(VAR_CAL_TIN, 0)) .. " °C")
  self:updateView("lblCalTout", "text", "Tout : " .. string.format("%.3f", self:readNumber(VAR_CAL_TOUT, 0)) .. " °C")
  self:updateView("lblCalPhTarget", "text", "🎯 Cible recalage pH auto : " .. string.format("%.2f", self:readNumber(VAR_RECAL_PH_TARGET, 7.2)))

  self:updateView("lblRecalType", "text", "Dernier : " .. tostring(self:readVar(VAR_RECAL_TYPE) or "AUCUN"))
  self:updateView(
    "lblNightWindow",
    "text",
    "Fenêtre nocturne : " .. tostring(self:readVar(VAR_RECAL_NIGHT_START) or "--") ..
      " - " .. tostring(self:readVar(VAR_RECAL_NIGHT_END) or "--")
  )
  self:updateView("lblRecalAuto", "text", "Auto nocturne : " .. self:enableLabel(VAR_ENABLE_RECAL_AUTO))
  self:updateView("btnToggleRecalAuto", "text",
    self:onOff(VAR_ENABLE_RECAL_AUTO) == "ACTIVE" and "⛔ Désactiver l'auto" or "✅ Activer l'auto")
  self:updateView("lblRecalStable", "text", "Seuil stabilité Tin : " .. string.format("%.3f", self:readNumber(VAR_RECAL_STABLE, 0.2)) .. " °C")

  self:updateView("lblPhRange", "text",
    "Plage pH sûre : " .. string.format("%.2f", self:readNumber(VAR_PH_MIN, 6.8)) ..
      " - " .. string.format("%.2f", self:readNumber(VAR_PH_MAX, 8.0)))
  self:updateView("lblDeltaMax", "text", "Écart max Tin/Tout : " .. string.format("%.2f", self:readNumber(VAR_DELTA_MAX, 5.0)) .. " °C")
  self:updateView("lblRecalMaxDelta", "text", "Garde-fou correction max : " .. string.format("%.2f", self:readNumber(VAR_RECAL_MAX_DELTA, 8.0)) .. " °C")

  -- Liste des alertes : seules les alertes actuellement actives sont affichees
  -- (label + bouton d'activation le cas echeant) ; sinon, message "aucune alerte".
  local alerts = {
    { label = "lblAlertCaptorName", button = "btnToggleCaptor", name = "Panne capteur", varAlert = VAR_ALERT_CAPTOR, varEnable = VAR_ENABLE_CAPTOR },
    { label = "lblAlertDeltaName", button = "btnToggleDelta", name = "Écart Tin/Tout", varAlert = VAR_ALERT_DELTA, varEnable = VAR_ENABLE_DELTA },
    { label = "lblAlertPhName", button = "btnTogglePh", name = "pH hors plage", varAlert = VAR_ALERT_PH, varEnable = VAR_ENABLE_PH },
    { label = "lblAlertRecalName", button = "btnToggleRecal", name = "Dérive recalibrage", varAlert = VAR_ALERT_RECAL, varEnable = VAR_ENABLE_RECAL },
    { label = "lblAlertMailName", name = "Emails de synthèse", varAlert = VAR_ALERT_MAIL },
  }

  local activeCount = 0
  for _, a in ipairs(alerts) do
    -- Comparaison numerique (pas de string "1" exact) : robuste au format "1.00" envoye par i2c-FL.py.
    local isActive = self:readNumber(a.varAlert, 0) == 1
    if isActive then activeCount = activeCount + 1 end
    self:updateView(a.label, "text", a.name .. " : 🚨 EN ALERTE")
    self:updateView(a.label, "visible", isActive)
    if a.button then
      self:updateView(a.button, "text", self:enableLabel(a.varEnable))
      self:updateView(a.button, "visible", isActive)
    end
  end
  self:updateView("lblNoAlerts", "visible", activeCount == 0)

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

function QuickApp:phTargetMinus() self:writeVar(VAR_RECAL_PH_TARGET, string.format("%.2f", self:readNumber(VAR_RECAL_PH_TARGET, 7.2) - 0.1)); self:refresh() end
function QuickApp:phTargetPlus() self:writeVar(VAR_RECAL_PH_TARGET, string.format("%.2f", self:readNumber(VAR_RECAL_PH_TARGET, 7.2) + 0.1)); self:refresh() end

function QuickApp:stableMinus()
  local v = math.max(0.05, self:readNumber(VAR_RECAL_STABLE, 0.2) - 0.05)
  self:writeVar(VAR_RECAL_STABLE, string.format("%.3f", v))
  self:refresh()
end

function QuickApp:stablePlus()
  local v = self:readNumber(VAR_RECAL_STABLE, 0.2) + 0.05
  self:writeVar(VAR_RECAL_STABLE, string.format("%.3f", v))
  self:refresh()
end

function QuickApp:phMinMinus() self:writeVar(VAR_PH_MIN, string.format("%.2f", self:readNumber(VAR_PH_MIN, 6.8) - 0.1)); self:refresh() end
function QuickApp:phMinPlus() self:writeVar(VAR_PH_MIN, string.format("%.2f", self:readNumber(VAR_PH_MIN, 6.8) + 0.1)); self:refresh() end
function QuickApp:phMaxMinus() self:writeVar(VAR_PH_MAX, string.format("%.2f", self:readNumber(VAR_PH_MAX, 8.0) - 0.1)); self:refresh() end
function QuickApp:phMaxPlus() self:writeVar(VAR_PH_MAX, string.format("%.2f", self:readNumber(VAR_PH_MAX, 8.0) + 0.1)); self:refresh() end

function QuickApp:deltaMaxMinus()
  local v = math.max(0.5, self:readNumber(VAR_DELTA_MAX, 5.0) - 0.5)
  self:writeVar(VAR_DELTA_MAX, string.format("%.2f", v))
  self:refresh()
end
function QuickApp:deltaMaxPlus() self:writeVar(VAR_DELTA_MAX, string.format("%.2f", self:readNumber(VAR_DELTA_MAX, 5.0) + 0.5)); self:refresh() end

function QuickApp:recalMaxDeltaMinus()
  local v = math.max(0.5, self:readNumber(VAR_RECAL_MAX_DELTA, 8.0) - 0.5)
  self:writeVar(VAR_RECAL_MAX_DELTA, string.format("%.2f", v))
  self:refresh()
end
function QuickApp:recalMaxDeltaPlus() self:writeVar(VAR_RECAL_MAX_DELTA, string.format("%.2f", self:readNumber(VAR_RECAL_MAX_DELTA, 8.0) + 0.5)); self:refresh() end
