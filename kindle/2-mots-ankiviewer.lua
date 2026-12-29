--[[
Patch KOReader : « Mettre à jour mes mots d'anglais »

Récupère la liste de mots d'anglais en ligne et la place dans le module Ankiviewer (ZenPM),
dans le paquet « Nadir - Anglais - Vocabulaire ». La progression des mots déjà présents est
conservée ; les mots retirés de la liste sont retirés de ce paquet. Les autres paquets ne sont
jamais touchés.

Installation : installer Ankiviewer depuis ZenPM, copier ce fichier dans koreader/patches/,
puis redémarrer KOReader.
Automatique : au démarrage de KOReader, puis toutes les heures quand la Kindle est allumée avec le Wi-Fi.
À la main : Outils › « Mettre à jour mes mots d'anglais ».
Réviser : Outils › « Anki Viewer », puis « Decks » pour choisir le paquet.
Ce patch ne touche ni à la mise en veille ni aux réglages de KOReader.
]]
local URL = "https://raw.githubusercontent.com/NadirGV/devoirsSohan/main/kindle/mots-anglais.json"
local PAQUET = "Nadir - Anglais - Vocabulaire"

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

-- Renvoie : réussi, message, changement
local dernier -- dernière liste déjà rangée depuis le démarrage
local function mettreAJour(forcer)
    -- KOReader ajoute lui-même le dossier des modules actifs aux chemins de recherche
    local okDB, AnkiDB = pcall(require, "ankiviewer_db")
    if not okDB or type(AnkiDB) ~= "table" then
        return false, "Ankiviewer n'est pas installé ou pas activé"
    end
    if type(AnkiDB.mergeDeckFromPairs) ~= "function" then
        return false, "version d'Ankiviewer trop ancienne (il faut la 1.4.0)"
    end
    local texte, raison = telecharger()
    if not texte then return false, raison end
    if texte == dernier and not forcer then return true, "déjà à jour", false end
    local ok, donnees = pcall(require("json").decode, texte)
    if not ok or type(donnees) ~= "table" or type(donnees.mots) ~= "table" then
        return false, "liste de mots illisible"
    end
    local cartes = {}
    for _, m in ipairs(donnees.mots) do
        if type(m) == "table" and type(m.front) == "string" and m.front ~= "" and type(m.back) == "string" then
            cartes[#cartes + 1] = { front = m.front, back = m.back, key = "mots-anglais:" .. m.front }
        end
    end
    if #cartes == 0 then return false, "liste de mots vide" end
    local okM, id, nombre, bilan = pcall(AnkiDB.mergeDeckFromPairs, PAQUET, cartes, true)
    if not okM then return false, tostring(id) end
    if not id then return false, tostring(nombre) end
    dernier = texte
    local ajoutes = bilan and bilan.added or 0
    local retires = bilan and bilan.removed or 0
    if ajoutes == 0 and retires == 0 then return true, nombre .. " mots, déjà à jour", false end
    return true, nombre .. " mots dans Ankiviewer (" .. ajoutes .. " nouveaux)", true
end

local function automatique()
    if NetworkMgr:isOnline() then
        local ok, reussi, message, change = pcall(mettreAJour)
        if ok and reussi and change then
            UIManager:show(InfoMessage:new{ text = message, timeout = 3 })
        elseif not (ok and reussi) then
            logger.warn("Mots Ankiviewer :", ok and message or reussi)
        end
    end
    UIManager:scheduleIn(60 * 60, automatique)
end
UIManager:scheduleIn(45, automatique)

local function maintenant()
    NetworkMgr:runWhenOnline(function()
        local ok, reussi, message = pcall(mettreAJour, true)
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
        for _, v in ipairs(ordre.tools) do if v == "mots_ankiviewer" then present = true end end
        if not present then table.insert(ordre.tools, 1, "mots_ankiviewer") end
    end
    local orig = Menu.setUpdateItemTable
    Menu.setUpdateItemTable = function(self, ...)
        self.menu_items.mots_ankiviewer = { text = "Mettre à jour mes mots d'anglais", callback = maintenant }
        return orig(self, ...)
    end
end
ajouterAuMenu("apps/filemanager/filemanagermenu", "ui/elements/filemanager_menu_order")
ajouterAuMenu("apps/reader/modules/readermenu", "ui/elements/reader_menu_order")
