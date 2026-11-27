-- Copyright (c) 2026 DarthRev1. All rights reserved.
-- Pixel link: the real-time road from the game to the BabelChat program. Addons cannot write
-- files or talk to programs, and the game writes its chat log only when it closes it, so every
-- chat message is drawn here as a thin strip of coloured squares at the top left corner of the
-- screen; the program reads the strip several times a second and decodes it back to text.
-- Strip: N squares of PX x PH screen pixels (one pixel high), shown only while there is news. Each square = one 6-bit symbol (4 levels per colour).
-- Packet: 4 marker squares, sequence number, length (2 squares), checksum, then the payload:
-- a slice of one continuous byte stream of records, each ending with "\n":
--   C <type> <channel number> <channel> <author> <author's language> <text> <class colour rrggbb>
--   U <name> <language>     (a player with BabelChat)      M <my name> <my language>
-- Fields are separated by tabs. One packet stays on screen at least 0.1 s.
local ADDON, ns = ...
local N, PX, PH, HEAD = 256, 3, 1, 8   -- squares, their width and height in screen pixels
local CAP = math.floor((N - HEAD) / 4) * 3          -- payload bytes per packet (186)
local MARK = {51, 12, 51, 12}                       -- magenta, green, magenta, green
local floor = math.floor
local pending, seq, strip, tex, last = "", 0, nil, {}, 0
ns.LINK = {N = N, PX = PX, PH = PH, HEAD = HEAD, CAP = CAP, MARK = MARK}
local SHOWN = 1.0   -- seconds the strip stays visible after the last packet; hidden the rest of the time

local function setSym(i, s)
  local t = tex[i]
  if t then t:SetColorTexture(floor(s / 16) % 4 / 3, floor(s / 4) % 4 / 3, s % 4 / 3, 1) end
end

-- bytes -> the symbols of one packet (also used by the tests)
function ns.LinkPacket(chunk, sq)
  local out, sum = {MARK[1], MARK[2], MARK[3], MARK[4], sq % 64, floor(#chunk / 64), #chunk % 64, 0}, 0
  for i = 1, #chunk, 3 do
    local b1, b2, b3 = chunk:byte(i, i + 2)
    b2, b3 = b2 or 0, b3 or 0
    sum = sum + b1 + b2 + b3
    local n = b1 * 65536 + b2 * 256 + b3
    out[#out + 1] = floor(n / 262144); out[#out + 1] = floor(n / 4096) % 64
    out[#out + 1] = floor(n / 64) % 64; out[#out + 1] = n % 64
  end
  out[8] = sum % 64
  for i = #out + 1, N do out[i] = 0 end
  return out
end

local function show()
  if #pending == 0 then
    if strip:GetAlpha() > 0 and GetTime() - last > SHOWN then strip:SetAlpha(0) end
    return
  end
  if GetTime() - last < 0.1 then return end
  strip:SetAlpha(1)
  local chunk = pending:sub(1, CAP)
  pending = pending:sub(CAP + 1)
  seq = (seq + 1) % 64
  last = GetTime()
  local p = ns.LinkPacket(chunk, seq)
  for i = 1, N do setSym(i, p[i]) end
end

local function build()
  if strip then return end
  -- no parent: stays on screen with the interface hidden (Alt+Z); 1 unit = 1 screen pixel
  strip = CreateFrame("Frame", "BabelWoWLink")
  strip:SetFrameStrata("TOOLTIP"); strip:SetFrameLevel(10000)
  local _, h = GetPhysicalScreenSize()
  strip:SetScale(768 / (h or 768))
  strip:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 0, 0)
  strip:SetSize(N * PX, PH)
  for i = 1, N do
    local t = strip:CreateTexture(nil, "OVERLAY")
    t:SetSize(PX, PH); t:SetPoint("TOPLEFT", strip, "TOPLEFT", (i - 1) * PX, 0)
    tex[i] = t
  end
  local p = ns.LinkPacket("", 0)
  for i = 1, N do setSym(i, p[i]) end
  strip:SetAlpha(0)
  strip:SetScript("OnUpdate", show)
  strip:Show()
end

local function clean(s)
  s = tostring(s or "")
  s = s:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""):gsub("|H.-|h(.-)|h", "%1"):gsub("|T.-|t", ""):gsub("[\t\r\n]", " ")
  return s
end
function ns.LinkSend(...)
  local parts = {}
  for i = 1, select("#", ...) do parts[i] = clean((select(i, ...))) end
  pending = pending .. table.concat(parts, "\t") .. "\n"
  if #pending > 30000 then pending = pending:sub(-20000):gsub("^[^\n]*\n", "") end   -- never fall far behind
end

local EVENTS = {"SAY", "YELL", "EMOTE", "TEXT_EMOTE", "WHISPER", "WHISPER_INFORM", "PARTY", "PARTY_LEADER", "RAID",
  "RAID_LEADER", "RAID_WARNING", "INSTANCE_CHAT", "INSTANCE_CHAT_LEADER", "GUILD", "OFFICER", "CHANNEL", "SYSTEM",
  "MONSTER_SAY", "MONSTER_YELL", "MONSTER_WHISPER", "MONSTER_EMOTE", "RAID_BOSS_EMOTE", "LOOT", "MONEY", "SKILL",
  "TRADESKILLS", "BN_WHISPER", "BN_WHISPER_INFORM", "ACHIEVEMENT", "GUILD_ACHIEVEMENT"}
local f = CreateFrame("Frame")
for _, e in ipairs(EVENTS) do pcall(f.RegisterEvent, f, "CHAT_MSG_" .. e) end
f:RegisterEvent("PLAYER_LOGIN")
-- the author's class colour, exactly as the game colours names (RAID_CLASS_COLORS / CUSTOM_CLASS_COLORS)
local function classColor(guid)
  if type(guid) ~= "string" or guid == "" or not GetPlayerInfoByGUID then return "" end
  local ok, _, class = pcall(GetPlayerInfoByGUID, guid)
  local c = ok and class and ((CUSTOM_CLASS_COLORS or {})[class] or (RAID_CLASS_COLORS or {})[class])
  if not c then return "" end
  return ("%02x%02x%02x"):format(floor(c.r * 255 + 0.5), floor(c.g * 255 + 0.5), floor(c.b * 255 + 0.5))
end
f:SetScript("OnEvent", function(_, event, text, author, _, _, _, _, _, num, chan, _, _, guid)
  if event == "PLAYER_LOGIN" then
    build()
    ns.LinkSend("M", (ns.DB and ns.DB.me) or UnitName("player"), ns.Lang())
    return
  end
  if issecretvalue and (issecretvalue(text) or issecretvalue(author)) then return end
  local typ = event:sub(10)
  if typ == "CHANNEL" and ns.CollectOnly and ns.CollectOnly(chan) then return end   -- joined only for the collection
  local lang = author and ns.UserLang and ns.UserLang(author) or ""
  if issecretvalue and issecretvalue(guid) then guid = nil end
  ns.LinkSend("C", typ, typ == "CHANNEL" and num or "", typ == "CHANNEL" and chan or "", author or "", lang or "", text, classColor(guid))
end)
