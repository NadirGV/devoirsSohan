--[[
Patch KOReader : « Mettre à jour mes mots Kanki »

Récupère la liste de mots d'anglais en ligne et la place dans Kanki, dans le paquet
« Nadir - Anglais - Vocabulaire ». Les autres paquets ne sont jamais touchés : seul un bloc
délimité, ajouté à la fin de kanki_config.js, est créé puis remplacé.

Installation : copier ce fichier dans koreader/patches/ puis redémarrer KOReader.
Automatique : au démarrage de KOReader, puis toutes les heures quand la Kindle est allumée avec le Wi-Fi.
À la main : Outils › « Mettre à jour mes mots Kanki ».
Ce patch ne touche ni à la mise en veille ni aux réglages de KOReader.
]]
local URL = "https://raw.githubusercontent.com/NadirGV/devoirsSohan/main/kindle/mots-anglais.json"
local FICHIER = "/mnt/us/documents/kanki/js/kanki_config.js"
local PAQUET = "Nadir - Anglais - Vocabulaire"
local DEBUT = "// >>> MOTS D'ANGLAIS (bloc automatique, ne pas modifier)"
local FIN = "// <<< MOTS D'ANGLAIS"

local UIManager = require("ui/uimanager")
local InfoMessage = require("ui/widget/infomessage")
local NetworkMgr = require("ui/network/manager")
local logger = require("logger")

local function telecharger()
    local http = require("socket.http")
    local ltn12 = require("ltn12")
    local socketutil = require("socketutil")
    local morceaux = {}
    socketutil:set_timeout(8, 15)
    local ok, code = pcall(function()
        local _, c = http.request{ url = URL, sink = ltn12.sink.table(morceaux) }
        return c
    end)
    socketutil:reset_timeout()
    if not ok or code ~= 200 then return nil, "téléchargement impossible (" .. tostring(code) .. ")" end
    return table.concat(morceaux)
end

-- Texte Lua -> chaîne JavaScript sûre
local function js(s)
    s = tostring(s):gsub("\\", "\\\\"):gsub('"', '\\"'):gsub("[%c]", " "):gsub("</", "<\\/")
    s = s:gsub("\226\128\168", " "):gsub("\226\128\169", " ")
    return '"' .. s .. '"'
end

local function lireFichier(chemin)
    local f = io.open(chemin, "rb")
    if not f then return nil end
    local t = f:read("*a")
    f:close()
    return t
end

local function ecrireFichier(chemin, texte)
    local f = io.open(chemin, "wb")
    if not f then return false end
    local ok = f:write(texte)
    return f:close() and ok and lireFichier(chemin) == texte
end

local function construireBloc(mots)
    local lignes = {}
    for _, m in ipairs(mots) do
        if type(m) == "table" and type(m.front) == "string" and type(m.back) == "string" then
            lignes[#lignes + 1] = '  {"front": ' .. js(m.front) .. ', "back": ' .. js(m.back) .. "}"
        end
    end
    if #lignes == 0 then return nil end
    local p = js(PAQUET)
    return table.concat({
        DEBUT,
        "if (KANKI_CONFIG.levels.indexOf(" .. p .. ") < 0) { KANKI_CONFIG.levels.push(" .. p .. "); }",
        "VOCABULARY[" .. p .. "] = [",
        table.concat(lignes, ",\n"),
        "];",
        FIN,
    }, "\n"), #lignes
end

-- Renvoie : réussi, message, changement
local function mettreAJour()
    local config = lireFichier(FICHIER)
    if not config then return false, "Kanki introuvable (documents/kanki/js/kanki_config.js)" end
    if not (config:find("KANKI_CONFIG", 1, true) and config:find("VOCABULARY", 1, true)) then
        return false, "kanki_config.js n'a pas le format attendu"
    end
    local texte, raison = telecharger()
    if not texte then return false, raison end
    local ok, donnees = pcall(require("json").decode, texte)
    if not ok or type(donnees) ~= "table" or type(donnees.mots) ~= "table" then
        return false, "liste de mots illisible"
    end
    local bloc, nombre = construireBloc(donnees.mots)
    if not bloc then return false, "liste de mots vide" end

    local nouveau
    local a = config:find(DEBUT, 1, true)
    if a then
        local _, b = config:find(FIN, a, true)
        if not b then return false, "bloc automatique abîmé dans kanki_config.js" end
        nouveau = config:sub(1, a - 1) .. bloc .. config:sub(b + 1)
    else
        nouveau = (config:gsub("%s+$", "")) .. "\n\n" .. bloc .. "\n"
    end
    if nouveau == config then return true, nombre .. " mots, déjà à jour", false end

    if not lireFichier(FICHIER .. ".sauvegarde") and not ecrireFichier(FICHIER .. ".sauvegarde", config) then
        return false, "sauvegarde impossible"
    end
    local tmp = FICHIER .. ".tmp"
    if not ecrireFichier(tmp, nouveau) then
        os.remove(tmp)
        return false, "écriture impossible"
    end
    if not os.rename(tmp, FICHIER) then
        os.remove(tmp)
        return false, "remplacement impossible"
    end
    return true, nombre .. " mots envoyés dans Kanki", true
end

local function automatique()
    if NetworkMgr:isOnline() then
        local ok, reussi, message, change = pcall(mettreAJour)
        if ok and reussi and change then
            UIManager:show(InfoMessage:new{ text = message, timeout = 3 })
        elseif not (ok and reussi) then
            logger.warn("Mots Kanki :", ok and message or reussi)
        end
    end
    UIManager:scheduleIn(60 * 60, automatique)
end
UIManager:scheduleIn(35, automatique)

local function maintenant()
    NetworkMgr:runWhenOnline(function()
        local ok, reussi, message = pcall(mettreAJour)
        local texte = (ok and reussi) and message or ("Échec : " .. tostring(ok and message or reussi))
        UIManager:show(InfoMessage:new{ text = texte, timeout = 6 })
    end)
end

local function ajouterAuMenu(module_menu, module_ordre)
    local okM, Menu = pcall(require, module_menu)
    local okO, ordre = pcall(require, module_ordre)
    if not (okM and okO) then return end
    if ordre.tools then
        local present = false
        for _, v in ipairs(ordre.tools) do if v == "mots_kanki" then present = true end end
        if not present then table.insert(ordre.tools, 1, "mots_kanki") end
    end
    local orig = Menu.setUpdateItemTable
    Menu.setUpdateItemTable = function(self, ...)
        self.menu_items.mots_kanki = { text = "Mettre à jour mes mots Kanki", callback = maintenant }
        return orig(self, ...)
    end
end
ajouterAuMenu("apps/filemanager/filemanagermenu", "ui/elements/filemanager_menu_order")
ajouterAuMenu("apps/reader/modules/readermenu", "ui/elements/reader_menu_order")
