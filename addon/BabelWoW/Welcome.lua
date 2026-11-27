-- Copyright (c) 2026 DarthRev1. All rights reserved.
-- The welcome screen. Page 1: a greeting in every language and the choice of your language,
-- which is both the language of the addon and the language the chat is translated into.
-- Page 2: in that language, what BabelChat is and what its two parts do.
-- Shown at the first login (until "Start" is pressed), again with /babel welcome or from the settings.
local ADDON, ns = ...
local frame

local function greetings()
  local t = {}
  for _, l in ipairs(ns.LANGS) do t[#t + 1] = ns.STR.hello[l] or ns.STR.hello.en end
  return table.concat(t, "   ")
end

local function build()
  frame = CreateFrame("Frame", "BabelWoWWelcome", UIParent, "BasicFrameTemplateWithInset")
  frame:SetSize(490, 480)
  frame:SetPoint("CENTER")
  frame:SetFrameStrata("DIALOG")
  frame:SetClampedToScreen(true)
  frame:SetMovable(true); frame:EnableMouse(true)
  frame:RegisterForDrag("LeftButton")
  frame:SetScript("OnDragStart", frame.StartMoving)
  frame:SetScript("OnDragStop", frame.StopMovingOrSizing)
  tinsert(UISpecialFrames, "BabelWoWWelcome")   -- Esc closes it (it comes back at the next login)
  local title = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
  title:SetPoint("TOP", 0, -5); title:SetText("BabelChat")
  local logo = frame:CreateTexture(nil, "ARTWORK")
  logo:SetSize(48, 48); logo:SetPoint("TOP", 0, -34)
  logo:SetTexture("Interface\\AddOns\\BabelWoW\\icon")

  -- page 1: greeting + language
  local p1 = CreateFrame("Frame", nil, frame); p1:SetAllPoints()
  local g = p1:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
  g:SetPoint("TOP", 0, -92); g:SetWidth(450); g:SetText(greetings())
  local pick = p1:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
  pick:SetPoint("TOP", g, "BOTTOM", 0, -18); pick:SetWidth(450)
  local note = p1:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
  note:SetPoint("TOP", pick, "BOTTOM", 0, -6); note:SetWidth(450)
  -- the two lines speak the language of the button under the mouse
  local function hint(l)
    pick:SetText(ns.STR.pick[l] or ns.STR.pick.en)
    note:SetText(ns.STR.pick_note[l] or ns.STR.pick_note.en)
  end
  for i, l in ipairs(ns.LANGS) do
    local b = CreateFrame("Button", nil, p1, "UIPanelButtonTemplate")
    local col, row = (i - 1) % 3, math.floor((i - 1) / 3)
    b:SetSize(140, 26)
    b:SetPoint("TOP", note, "BOTTOM", (col - 1) * 150, -18 - row * 34)
    b:SetText(ns.NAMES[l])
    b:SetScript("OnEnter", function() hint(l) end)
    b:SetScript("OnClick", function() ns.SetLang(l); frame.show(2) end)
  end

  -- page 2: what BabelChat is, in the chosen language
  local p2 = CreateFrame("Frame", nil, frame); p2:SetAllPoints()
  local h = p2:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
  h:SetPoint("TOP", 0, -92); h:SetWidth(450)
  local body = p2:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
  body:SetPoint("TOPLEFT", 26, -126); body:SetWidth(438); body:SetJustifyH("LEFT"); body:SetSpacing(2)
  local back = CreateFrame("Button", nil, p2, "UIPanelButtonTemplate")
  back:SetSize(120, 26); back:SetPoint("BOTTOMLEFT", 20, 16)
  back:SetScript("OnClick", function() frame.show(1) end)
  local start = CreateFrame("Button", nil, p2, "UIPanelButtonTemplate")
  start:SetSize(170, 26); start:SetPoint("BOTTOMRIGHT", -20, 16)
  start:SetScript("OnClick", function() ns.DB.welcomed = true; frame:Hide() end)

  function frame.show(page)
    frame.page = page
    if page == 1 then
      p2:Hide(); p1:Show(); hint(ns.Lang())
    else
      p1:Hide(); p2:Show()
      local L = ns.L
      h:SetText(L("intro_title"))
      body:SetText(L("intro_1") .. "\n\n" .. L("intro_2") .. "\n\n" .. L("intro_3") .. "\n\n" .. L("intro_4"):format(ns.NAMES[ns.Lang()]))
      back:SetText(L("back")); start:SetText(L("start"))
    end
  end
end

function ns.ShowWelcome(page)
  if not frame then build() end
  frame.show(page or 1)
  frame:Show()
end
function ns.RefreshWelcome()
  if frame and frame:IsShown() and frame.page == 2 then frame.show(2) end
end
