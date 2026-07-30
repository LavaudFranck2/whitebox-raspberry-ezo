--[[
Scene HC3 "i2c-fl Notifications" : notification push a chaque changement
d'une des 4 variables d'alerte publiees par i2c-FL.py.

Installation (a faire manuellement dans l'UI HC3, comme pour le Quick App) :
1. Panneau de configuration > Scenes > "+" (Nouvelle scene) > Scene LUA.
2. Donnez-lui un nom (ex: "i2c-fl Notifications"), mode = "Automatique".
3. Dans l'onglet "Declencheurs" (trigger), ajoutez 4 declencheurs "Variable
   globale change" (un par variable) : HC3_ALERT_VAR, HC3_DELTA_ALERT_VAR,
   HC3_PH_ALERT_VAR, HC3_RECAL_ISSUE_VAR, operateur "all" -> "any" (au moins
   un declencheur suffit a lancer la scene). C'est plus fiable de le faire
   depuis l'editeur graphique HC3 que de deviner le format JSON du trigger.
4. Collez le code ci-dessous dans l'onglet "Actions".
5. Adaptez USER_IDS ci-dessous a vos utilisateurs HC3 (api.get("/users") pour
   les lister). Valeurs actuelles observees sur cette installation : 2 (admin),
   688 (FranckLavaud).
--]]

local USER_IDS = {2, 688}

local ALERTS = {
  {var = "HC3_ALERT_VAR", label = "Panne capteur"},
  {var = "HC3_DELTA_ALERT_VAR", label = "Ecart Tin/Tout anormal"},
  {var = "HC3_PH_ALERT_VAR", label = "pH hors plage"},
  {var = "HC3_RECAL_ISSUE_VAR", label = "Derive de recalibrage repetee"},
}

local function isActive(varName)
  local value = fibaro.getGlobalVariable(varName)
  return tonumber(value) == 1
end

local actives = {}
for _, alert in ipairs(ALERTS) do
  if isActive(alert.var) then
    table.insert(actives, alert.label)
  end
end

if #actives > 0 then
  local message = "i2c-fl piscine - ALERTE(S) EN COURS : " .. table.concat(actives, ", ")
  fibaro.debug("i2c-fl", message)
  fibaro.alert("push", USER_IDS, message)
else
  fibaro.debug("i2c-fl", "i2c-fl piscine - alertes revenues a la normale")
end
