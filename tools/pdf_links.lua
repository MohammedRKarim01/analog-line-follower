-- pandoc filter for the PDF build:
--  * repo-relative links become absolute GitHub links when REPO_URL is set
--    (e.g. REPO_URL=https://github.com/<user>/<repo>), otherwise the link text
--    is kept and the repository path is shown after it, so nothing points at a
--    file that is missing from a standalone PDF;
--  * the KiCad schematic image is placed on its own landscape page.
local repo = os.getenv("REPO_URL")
local base = "docs/report/"

local function normalize(path)
  local parts = {}
  for seg in (base .. path):gmatch("[^/]+") do
    if seg == ".." then table.remove(parts) elseif seg ~= "." then table.insert(parts, seg) end
  end
  return table.concat(parts, "/")
end

function Link(el)
  local t = el.target
  if t:match("^%a+://") or t:match("^#") or t:match("^mailto:") then return nil end
  local p = normalize(t:gsub("#.*$", ""))
  if repo and repo ~= "" then
    el.target = repo .. "/blob/main/" .. p
    return el
  end
  local out = {}
  for _, x in ipairs(el.content) do table.insert(out, x) end
  table.insert(out, pandoc.Space())
  table.insert(out, pandoc.Code("[" .. p .. "]"))
  return out
end

function Para(el)
  if #el.content == 1 and el.content[1].t == "Image" and el.content[1].src:match("LineFollower_schematic%.png$") then
    local img = el.content[1]
    return {
      pandoc.RawBlock("latex", "\\begin{landscape}\\begin{figure}[p]\\centering"),
      pandoc.RawBlock("latex", "\\includegraphics[width=\\linewidth,height=0.92\\textheight,keepaspectratio]{" .. img.src .. "}"),
      pandoc.RawBlock("latex", "\\caption{KiCad schematic, Rev C (full-resolution PDF in hardware/kicad/)}\\end{figure}\\end{landscape}"),
    }
  end
end

-- pandoc >= 3 wraps a lone image in a Figure block
function Figure(el)
  local found
  el:walk({Image = function(img) if img.src:match("LineFollower_schematic%.png$") then found = img end end})
  if found then
    return {
      pandoc.RawBlock("latex", "\\begin{landscape}\\begin{figure}[p]\\centering"),
      pandoc.RawBlock("latex", "\\includegraphics[width=\\linewidth,height=0.92\\textheight,keepaspectratio]{" .. found.src .. "}"),
      pandoc.RawBlock("latex", "\\caption{KiCad schematic, Rev C (full-resolution PDF in hardware/kicad/)}\\end{figure}\\end{landscape}"),
    }
  end
end
