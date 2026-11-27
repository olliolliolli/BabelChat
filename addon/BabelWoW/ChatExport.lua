-- Copyright (c) 2026 DarthRev1. All rights reserved.
-- Saves the player's chat setup (windows, tabs, message types, channels, colours, font
-- sizes) for the BabelChat desktop app, turns on the chat log it reads, and can hide the
-- game's chat windows while the input box stays usable.
local ADDON, ns = ...

local function snapshot()
  local DB = BabelWoWDB; if not DB then return end
  local out = {windows = {}, colors = {}, channels = {}, saved = time(), player = UnitName("player"), realm = GetRealmName()}
  for i = 1, (NUM_CHAT_WINDOWS or 10) do
    local ok, name, size, r, g, b, a, shown, locked, docked = pcall(GetChatWindowInfo, i)
    if ok and name and name ~= "" then
      local w = {id = i, name = name, size = size, alpha = a, shown = shown and true or false, docked = docked}
      local okm, types = pcall(function() return {GetChatWindowMessages(i)} end)
      w.types = okm and types or {}
      local okc, ch = pcall(function() return {GetChatWindowChannels(i)} end)
      w.channels = {}
      if okc then for j = 1, #ch, 2 do if type(ch[j]) == "string" then w.channels[#w.channels + 1] = ch[j] end end end
      out.windows[#out.windows + 1] = w
    end
  end
  if ChatTypeInfo then
    for k, v in pairs(ChatTypeInfo) do
      if type(v) == "table" and v.r then out.colors[k] = {math.floor(v.r * 255), math.floor(v.g * 255), math.floor(v.b * 255)} end
    end
  end
  local ok, list = pcall(function() return {GetChannelList()} end)
  if ok then for j = 1, #list, 3 do if type(list[j]) == "number" then out.channels[#out.channels + 1] = {list[j], list[j + 1]} end end end
  DB.chat = out
end
ns.ChatSnapshot = snapshot

-- hide/show the game's chat; the edit box is moved to UIParent so Enter still works
local moved
local function frames(fn)
  for i = 1, (NUM_CHAT_WINDOWS or 10) do
    for _, n in ipairs({"ChatFrame" .. i, "ChatFrame" .. i .. "Tab", "ChatFrame" .. i .. "ButtonFrame"}) do
      local f = _G[n]; if f then fn(f) end
    end
  end
  for _, n in ipairs({"GeneralDockManager", "ChatFrameMenuButton", "ChatFrameChannelButton", "QuickJoinToastButton"}) do
    local f = _G[n]; if f then fn(f) end
  end
end
function ns.ApplyChatHidden()
  local DB = BabelWoWDB; if not DB or InCombatLockdown() then return end
  -- Shown by default: the BabelChat window covers the messages, the game's
  -- input stays for Enter and all commands. /babel chat hide hides it all.
  local hide = DB.hideChat == true
  local eb = ChatFrame1EditBox
  if hide and eb and not moved then
    moved = {eb:GetParent(), {eb:GetPoint(1)}}
    eb:SetParent(UIParent); eb:ClearAllPoints(); eb:SetPoint("BOTTOMLEFT", UIParent, "BOTTOMLEFT", 12, 180); eb:SetWidth(420)
  elseif not hide and eb and moved then
    eb:SetParent(moved[1]); eb:ClearAllPoints()
    if moved[2][1] then eb:SetPoint(unpack(moved[2])) else eb:SetPoint("TOPLEFT", ChatFrame1, "BOTTOMLEFT", -5, -2) end
    moved = nil
  end
  frames(function(f) f:SetAlpha(hide and 0 or 1); if f.EnableMouse then pcall(f.EnableMouse, f, not hide) end end)
end

-- BabelChat reads Logs\WoWChatLog.txt. The game holds new lines back and writes them to the
-- file in batches, so in a quiet chat they could reach the program minutes late. Turning the
-- log off and on again makes the game write what it holds: done right after each chat message
-- (at most about twice a second). And the log is turned back on whenever something turned it off.
local CHAT_EVENTS = {"CHAT_MSG_SAY", "CHAT_MSG_YELL", "CHAT_MSG_EMOTE", "CHAT_MSG_TEXT_EMOTE", "CHAT_MSG_WHISPER",
  "CHAT_MSG_WHISPER_INFORM", "CHAT_MSG_PARTY", "CHAT_MSG_PARTY_LEADER", "CHAT_MSG_RAID", "CHAT_MSG_RAID_LEADER",
  "CHAT_MSG_RAID_WARNING", "CHAT_MSG_INSTANCE_CHAT", "CHAT_MSG_INSTANCE_CHAT_LEADER", "CHAT_MSG_GUILD", "CHAT_MSG_OFFICER",
  "CHAT_MSG_CHANNEL", "CHAT_MSG_SYSTEM", "CHAT_MSG_MONSTER_SAY", "CHAT_MSG_MONSTER_YELL", "CHAT_MSG_MONSTER_WHISPER",
  "CHAT_MSG_MONSTER_EMOTE", "CHAT_MSG_RAID_BOSS_EMOTE", "CHAT_MSG_LOOT", "CHAT_MSG_MONEY", "CHAT_MSG_SKILL",
  "CHAT_MSG_TRADESKILLS", "CHAT_MSG_BN_WHISPER", "CHAT_MSG_BN_WHISPER_INFORM", "CHAT_MSG_ACHIEVEMENT", "CHAT_MSG_GUILD_ACHIEVEMENT"}
local due, lastFlush = false, 0
local function flushLog()
  due, lastFlush = false, GetTime()
  if LoggingChat then pcall(LoggingChat, false); pcall(LoggingChat, true) end
end
local function flushSoon()
  if due then return end
  due = true
  C_Timer.After(math.max(0.15, 0.5 - (GetTime() - lastFlush)), flushLog)
end
local function keepLogging()
  if LoggingChat and not LoggingChat() then pcall(LoggingChat, true) end
end
ns.FlushLog = flushLog
local lf = CreateFrame("Frame")
for _, ev in ipairs(CHAT_EVENTS) do pcall(lf.RegisterEvent, lf, ev) end   -- an event this client lacks is skipped
lf:SetScript("OnEvent", flushSoon)

local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_LOGIN")
f:RegisterEvent("PLAYER_LOGOUT")
f:RegisterEvent("UPDATE_CHAT_WINDOWS")
f:RegisterEvent("CHANNEL_UI_UPDATE")
f:SetScript("OnEvent", function(_, e)
  if e == "PLAYER_LOGIN" then
    -- the desktop app reads Logs\WoWChatLog.txt: on now, and kept on
    keepLogging()
    C_Timer.NewTicker(3, keepLogging)
    C_Timer.After(3, function() snapshot(); ns.ApplyChatHidden() end)
    -- The game fades the chat back in (mouse over, new message): keep it hidden.
    C_Timer.NewTicker(1, function()
      local DB = BabelWoWDB
      if DB and DB.hideChat == true and not InCombatLockdown() then
        frames(function(f) if f:GetAlpha() > 0 then f:SetAlpha(0) end end)
      end
    end)
  else
    pcall(snapshot)
  end
end)
