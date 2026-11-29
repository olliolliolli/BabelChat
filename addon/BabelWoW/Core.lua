-- Copyright (c) 2026 DarthRev1. All rights reserved.
-- BabelWoW: the in-game part of BabelChat. Marks chat names of players who also use
-- BabelChat (with their language), adds the meaning of common MMO phrases in your language
-- under foreign messages, keeps what the BabelChat program reads (your language, the
-- "only players with BabelChat" setting, the players with the addon, your chat name) and
-- shows the welcome screen (Welcome.lua). Addons have no internet in WoW, so the full
-- translation is done by the BabelChat program on the PC.
local ADDON, ns = ...
local PREFIX = "BabelWoW"
local VER = "0.3.6"
ns.VER = VER
local ICON = "|TInterface\\AddOns\\BabelWoW\\icon:12:12|t"
local LOCALE = {enUS = "en", enGB = "en", deDE = "de", frFR = "fr", esES = "es", esMX = "es", itIT = "it", ptBR = "pt", ptPT = "pt", ruRU = "ru", plPL = "pl"}
-- whispers, party, raid: with "only players with BabelChat" the others get no help either
local GROUP_EVENTS = {CHAT_MSG_WHISPER = true, CHAT_MSG_PARTY = true, CHAT_MSG_PARTY_LEADER = true, CHAT_MSG_RAID = true,
  CHAT_MSG_RAID_LEADER = true, CHAT_MSG_RAID_WARNING = true, CHAT_MSG_INSTANCE_CHAT = true, CHAT_MSG_INSTANCE_CHAT_LEADER = true}
-- No hidden whispers: players with BabelChat announce themselves (H:lang) to the guild and the
-- group, nobody is asked (fewer hidden messages, nothing that looks like a bot, no server errors).

local DB
local users = {}        -- ["Name"] = lang (seen recently, kept for a week)
local lastHello = 0
local done = {}         -- lineID -> rewritten message (the filter runs once per chat frame)
local win               -- the settings window
-- made further down; declared here so the event handler (above them) can call them
local openWindow, minimapButton

function ns.Lang() return (DB and DB.lang) or LOCALE[GetLocale()] or "en" end
function ns.UserLang(name) return users[name] end   -- the language of a player with BabelChat, if known
local myLang = ns.Lang
function ns.L(key)
  local row = (ns.STR or {})[key]
  return row and (row[myLang()] or row.en) or key
end
local L = ns.L
-- a language's own name (the code itself if Locale.lua is missing)
local function langName(l) return (ns.NAMES and ns.NAMES[l]) or l end
local function secret(v) return issecretvalue and issecretvalue(v) end
local function out(s) DEFAULT_CHAT_FRAME:AddMessage("|cffd6b25eBabelChat|r: " .. s) end
ns.out = out

local function send(msg, chatType, target)
  if not (C_ChatInfo and C_ChatInfo.SendAddonMessage) then return end
  pcall(C_ChatInfo.SendAddonMessage, PREFIX, msg, chatType, target)
end
local function hello(chatType, target) lastHello = GetTime(); send("H:" .. myLang() .. ":" .. VER, chatType, target) end
local function announce()
  if IsInGuild() then hello("GUILD") end
  if IsInRaid() then hello("RAID") elseif IsInGroup() then hello("PARTY") end
end

-- language of a message when we don't know the sender
local function guess(msg)
  if msg:find("[\208\209]") then
    if msg:find("і") or msg:find("ї") or msg:find("є") or msg:find("ґ") or msg:find("І") then return "uk" end
    return "ru"
  end
  if msg:find("ß") or msg:find("ä") or msg:find("ö") or msg:find("ü") then return "de" end
  if msg:find("ą") or msg:find("ę") or msg:find("ł") or msg:find("ż") or msg:find("ś") then return "pl" end
  if msg:find("ñ") or msg:find("¿") or msg:find("¡") then return "es" end
  if msg:find("ç") or msg:find("è") or msg:find("ê") then return "fr" end
  if msg:find("ã") or msg:find("õ") then return "pt" end
  return nil   -- plain Latin: could be any language, so no guess
end

-- phrases found in a message, as text in the reader's language
local function phrases(msg)
  local low = " " .. msg:lower():gsub("[%p]", function(c) return c == "'" and c or " " end) .. " "
  low = low:gsub("%s+", " ")
  local lang, found, seen = myLang(), {}, {}
  for _, e in ipairs(ns.PHRASES) do
    for _, pat in ipairs(e.p) do
      local p = " " .. pat:gsub("[%p]", " "):gsub("%s+", " "):gsub("^ ", ""):gsub(" $", "") .. " "
      if low:find(p, 1, true) and not seen[e] then
        seen[e] = true
        found[#found + 1] = e[lang] or e.en
        break
      end
    end
    if #found >= 3 then break end
  end
  return found
end

local function isMe(author)
  local short = author and author:match("^[^-]+")
  return short ~= nil and (short == UnitName("player") or (DB and short == DB.me))
end

local function filter(self, event, msg, author, ...)
  if not DB or DB.off or secret(msg) or secret(author) or type(msg) ~= "string" then return false end
  local lineID = select(9, ...)
  if lineID and done[lineID] then return false, done[lineID], author, ... end
  if isMe(author) then return false end
  local lang = users[author] or guess(msg)
  local new = msg
  if users[author] then new = ICON .. "|cff8fd16a[" .. (ns.FLAG[lang] or "?") .. "]|r " .. new end
  -- (the grey phrase meanings after messages are gone: the user found them superfluous, BabelChat translates)
  if lineID then done[lineID] = new end
  return false, new, author, ...
end

local EVENTS = {"CHAT_MSG_SAY", "CHAT_MSG_YELL", "CHAT_MSG_WHISPER", "CHAT_MSG_PARTY", "CHAT_MSG_PARTY_LEADER",
  "CHAT_MSG_RAID", "CHAT_MSG_RAID_LEADER", "CHAT_MSG_RAID_WARNING", "CHAT_MSG_GUILD", "CHAT_MSG_OFFICER", "CHAT_MSG_CHANNEL",
  "CHAT_MSG_INSTANCE_CHAT", "CHAT_MSG_INSTANCE_CHAT_LEADER"}

-- one language for everything: the addon's texts and the chat translation in BabelChat
function ns.SetLang(l)
  if not (DB and ns.FLAG[l]) then return end
  DB.lang = l
  wipe(done)
  if ns.LinkSend then ns.LinkSend("M", DB.me or UnitName("player"), l) end
  announce()
  out(L("msg_lang"):format(langName(l)))
  if win and win:IsShown() then win:Refresh() end
  if ns.RefreshWelcome then ns.RefreshWelcome() end
end

local f = CreateFrame("Frame")
f:RegisterEvent("ADDON_LOADED")
f:RegisterEvent("PLAYER_LOGIN")
f:RegisterEvent("GROUP_ROSTER_UPDATE")
f:RegisterEvent("CHAT_MSG_ADDON")
f:SetScript("OnEvent", function(_, e, a1, a2, a3, a4)
  if e == "ADDON_LOADED" and a1 == ADDON then
    BabelWoWDB = BabelWoWDB or {}
    DB = BabelWoWDB
    ns.DB = DB
    DB.users = DB.users or {}
    local now = time()
    for k, v in pairs(DB.users) do
      if type(v) == "table" and now - (v.t or 0) < 7 * 86400 then users[k] = v.l else DB.users[k] = nil end
    end
  elseif e == "PLAYER_LOGIN" then
    if C_ChatInfo and C_ChatInfo.RegisterAddonMessagePrefix then C_ChatInfo.RegisterAddonMessagePrefix(PREFIX) end
    for _, ev in ipairs(EVENTS) do ChatFrame_AddMessageEventFilter(ev, filter) end
    C_Timer.After(5, announce)
    local ok, err = pcall(minimapButton)
    if not ok then out("minimap button error: " .. tostring(err)) end
    -- after an update that brought new files, /reload is not enough: the game sees them only after a restart
    if not (ns.STR and ns.ShowWelcome) then
      out("restart WoW completely (exit the game) to finish the update / повністю перезапусти WoW, щоб завершити оновлення")
    end
    if DB.welcomed ~= true then
      C_Timer.After(4, function() if ns.ShowWelcome then ns.ShowWelcome() end end)
    end
  elseif e == "GROUP_ROSTER_UPDATE" then
    C_Timer.After(2, announce)
  elseif e == "CHAT_MSG_ADDON" and a1 == PREFIX then
    local msg, chan, sender = a2, a3, a4
    if secret(msg) or secret(sender) or not sender then return end
    if msg == "Q" then return end   -- old versions ask by whisper: no hidden answer any more
    local l = msg:match("^H:(%a%a)")
    if l and ns.FLAG[l] then
      -- our own hello comes back under the name the chat shows for us (on this server
      -- with the surname): BabelChat needs it to leave our own lines untranslated
      local short, me = sender:match("^[^-]+"), UnitName("player")
      if short and me and GetTime() - lastHello < 10 and short:sub(1, #me) == me and l == myLang() then DB.me = short end
      if users[sender] ~= l and ns.LinkSend then ns.LinkSend("U", sender, l) end   -- the program learns it at once
      users[sender] = l
      DB.users[sender] = {l = l, t = time()}
    end
  end
end)

-- settings window: language, on/off, the game chat, "only players with BabelChat", welcome
openWindow = function()
  if not win then
    win = CreateFrame("Frame", "BabelWoWWindow", UIParent, "BasicFrameTemplateWithInset")
    win:SetSize(430, 400)
    win:SetPoint("CENTER")
    win:SetFrameStrata("DIALOG")
    win:SetClampedToScreen(true)
    win:SetMovable(true); win:EnableMouse(true)
    win:RegisterForDrag("LeftButton")
    win:SetScript("OnDragStart", win.StartMoving)
    win:SetScript("OnDragStop", win.StopMovingOrSizing)
    tinsert(UISpecialFrames, "BabelWoWWindow")   -- Esc closes it
    win.title = win:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    win.title:SetPoint("TOP", 0, -5)
    win.head = win:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    win.head:SetPoint("TOPLEFT", 16, -34)
    win.btns = {}
    for i, l in ipairs(ns.LANGS) do
      local b = CreateFrame("CheckButton", nil, win, "UIRadioButtonTemplate")
      local col, row = (i - 1) % 3, math.floor((i - 1) / 3)
      b:SetPoint("TOPLEFT", 18 + col * 134, -58 - row * 24)
      local fs = b:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
      fs:SetPoint("LEFT", b, "RIGHT", 4, 0); fs:SetText(langName(l))
      b:SetScript("OnClick", function() ns.SetLang(l) end)
      win.btns[l] = b
    end
    local y = -58 - 3 * 24 - 12
    local function check(key, get, set)
      local c = CreateFrame("CheckButton", nil, win, "UICheckButtonTemplate")
      c:SetPoint("TOPLEFT", 14, y); y = y - 38
      c.label = c:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
      c.label:SetPoint("LEFT", c, "RIGHT", 4, 0); c.label:SetWidth(360); c.label:SetJustifyH("LEFT")
      c.key, c.get = key, get
      c:SetScript("OnClick", function(self) set(self:GetChecked() and true or false) end)
      return c
    end
    win.en = check("set_on", function() return not DB.off end, function(v) DB.off = (not v) or nil end)
    win.hc = check("set_hide", function() return DB.hideChat == true end,
      function(v) DB.hideChat = v; if ns.ApplyChatHidden then ns.ApplyChatHidden() end end)
    win.ou = check("set_only", function() return DB.onlyUsers == true end, function(v) DB.onlyUsers = v; wipe(done) end)
    win.note = win:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    win.note:SetPoint("TOPLEFT", 50, y + 10); win.note:SetWidth(360); win.note:SetJustifyH("LEFT")
    y = y - 30
    -- sharing the collected chat to train BabelChat's translator: only with the player's consent (off by default)
    win.sh = check("set_share", function() return DB.shareCollect == true end, function(v) DB.shareCollect = v end)
    win.sh:SetScript("OnEnter", function(self)
      GameTooltip:SetOwner(self, "ANCHOR_RIGHT"); GameTooltip:AddLine(L("set_share"), 1, 1, 1, true)
      GameTooltip:AddLine(L("set_share_tip"), .8, .8, .8, true); GameTooltip:Show()
    end)
    win.sh:SetScript("OnLeave", function() GameTooltip:Hide() end)
    win.wb = CreateFrame("Button", nil, win, "UIPanelButtonTemplate")
    win.wb:SetSize(220, 24); win.wb:SetPoint("TOPLEFT", 18, y)
    win.wb:SetScript("OnClick", function() win:Hide(); if ns.ShowWelcome then ns.ShowWelcome() end end)
    win:SetHeight(-y + 40)
    function win:Refresh()
      self.title:SetText(L("set_title"))
      self.head:SetText(L("set_lang"))
      for l, b in pairs(self.btns) do b:SetChecked(l == myLang()) end
      for _, c in ipairs({self.en, self.hc, self.ou, self.sh}) do c.label:SetText(L(c.key)); c:SetChecked(c.get()) end
      self.note:SetText(L("set_only_tip"))
      self.wb:SetText(L("set_welcome"))
    end
  end
  win:Refresh(); win:Show()
end
ns.OpenSettings = function() openWindow() end

-- minimap button: left click opens the settings, right click on/off, drag moves it around the minimap
minimapButton = function()
  if not Minimap or _G.BabelWoWMinimapButton then return end
  local b = CreateFrame("Button", "BabelWoWMinimapButton", Minimap)
  b:SetSize(31, 31); b:SetFrameStrata("MEDIUM"); b:SetFrameLevel(8)
  b:RegisterForClicks("LeftButtonUp", "RightButtonUp"); b:RegisterForDrag("LeftButton")
  local bg = b:CreateTexture(nil, "BACKGROUND"); bg:SetSize(20, 20); bg:SetPoint("CENTER")
  bg:SetTexture("Interface\\Minimap\\UI-Minimap-Background")
  local ic = b:CreateTexture(nil, "ARTWORK"); ic:SetSize(20, 20); ic:SetPoint("CENTER")
  ic:SetTexture("Interface\\AddOns\\BabelWoW\\icon")
  local bd = b:CreateTexture(nil, "OVERLAY"); bd:SetSize(53, 53); bd:SetPoint("TOPLEFT")
  bd:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")
  b:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")
  local function place()
    local a = math.rad(DB.mmAngle or 200)
    b:ClearAllPoints(); b:SetPoint("CENTER", Minimap, "CENTER", math.cos(a) * 80, math.sin(a) * 80)
  end
  b:SetScript("OnDragStart", function(self)
    self:SetScript("OnUpdate", function()
      local mx, my = Minimap:GetCenter(); local x, y = GetCursorPosition(); local s = Minimap:GetEffectiveScale()
      DB.mmAngle = math.deg(math.atan2(y / s - my, x / s - mx)); place()
    end)
  end)
  b:SetScript("OnDragStop", function(self) self:SetScript("OnUpdate", nil) end)
  b:SetScript("OnClick", function(_, btn)
    if btn == "RightButton" then DB.off = not DB.off or nil; out(DB.off and L("off") or L("on")); if win then win:Refresh() end
    elseif win and win:IsShown() then win:Hide() else openWindow() end
  end)
  b:SetScript("OnEnter", function(self)
    GameTooltip:SetOwner(self, "ANCHOR_LEFT"); GameTooltip:AddLine("BabelChat")
    GameTooltip:AddLine(langName(myLang()) .. (DB.off and " - " .. L("off") or ""), 1, 1, 1)
    GameTooltip:AddLine(L("tip_left"), .8, .8, .8)
    GameTooltip:AddLine(L("tip_right"), .8, .8, .8)
    GameTooltip:AddLine(L("tip_drag"), .8, .8, .8)
    GameTooltip:Show()
  end)
  b:SetScript("OnLeave", function() GameTooltip:Hide() end)
  place()
  b:Show()
end

SLASH_BABELWOW1, SLASH_BABELWOW2 = "/babel", "/bw"
SlashCmdList.BABELWOW = function(cmd)
  cmd = ((cmd or ""):lower():gsub("^%s+", ""):gsub("%s+$", ""))
  local l = cmd:match("^lang%s+(%a%a)$")
  if l then
    if ns.FLAG[l] then ns.SetLang(l) else out(L("help_2")) end
  elseif cmd == "chat hide" or cmd == "chat show" then
    DB.hideChat = (cmd == "chat hide"); if ns.ApplyChatHidden then ns.ApplyChatHidden() end
    if ns.ChatSnapshot then ns.ChatSnapshot() end
  elseif cmd == "off" then DB.off = true; out(L("off"))
  elseif cmd == "on" then DB.off = nil; out(L("on"))
  elseif cmd == "welcome" then ns.ShowWelcome()
  elseif cmd == "mm" then
    local b = _G.BabelWoWMinimapButton
    if not b then out("minimap button: not created") else
      local p = b:GetParent(); local x, y = b:GetCenter()
      out(("minimap button: shown=%s visible=%s alpha=%.2f parent=%s at %s,%s"):format(tostring(b:IsShown()), tostring(b:IsVisible()),
        b:GetAlpha(), p and (p:GetName() or "?") or "nil", tostring(x and math.floor(x)), tostring(y and math.floor(y))))
      b:Show(); b:SetAlpha(1)
    end
  elseif cmd == "users" then
    local n = 0
    for k, v in pairs(users) do n = n + 1; out(k .. " [" .. (ns.FLAG[v] or "?") .. "]") end
    out(L("msg_users"):format(n))
  elseif cmd == "" then openWindow()
  else
    out("v" .. VER .. ", " .. L("msg_lang"):format(langName(myLang())))
    for _, k in ipairs({"help_1", "help_2", "help_3", "help_5"}) do out(L(k)) end
    out("/babel on | off")
  end
end
