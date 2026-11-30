-- Keep the native controls and accessible names; draw their current labels as SVG.
local function scope(page)
    local label = page:sub(1, 1):upper() .. page:sub(2)
    return 'main#panel > .tn-stage > .pf.sheet > .pf-nav:has(> .pf-groups > .pf-group > .pf-items > .nav-row[aria-label="' .. label .. '"][aria-selected="true"]) + .pf-scroll > '
end
local function root(page) return scope(page) .. '.pf-doc > ' end
local labels = {}
local pages = {}
local images = {}
local cachedKey = nil
local cachedCss = ""

local function fields(line)
    local result = {}
    for field in (line .. "\t"):gmatch("([^\t]*)\t") do table.insert(result, field) end
    return result
end

for line in tern.fs.read(tern.plugin.dir .. "/settings-labels.tsv", 1024 * 1024):gmatch("[^\r\n]+") do
    local row = fields(line)
    if #row == 2 then labels[row[1]] = row[2] end
end
for line in tern.fs.read(tern.plugin.dir .. "/settings-controls.tsv", 1024 * 1024):gmatch("[^\r\n]+") do
    local row = fields(line)
    if #row == 8 then
        pages[row[1]] = pages[row[1]] or {}
        table.insert(pages[row[1]], {
            row = row[2] .. "\t" .. row[3], item = tonumber(row[4]), selector = row[5], icon = row[6], source = row[7], mode = row[8],
        })
    end
end

local function xml(value)
    return value:gsub("&", "&amp;"):gsub("<", "&lt;"):gsub(">", "&gt;"):gsub('"', "&quot;")
end

local function labelImage(text, dark, icon)
    local key = text .. (dark and ":dark:" or ":light:") .. icon
    if images[key] then return images[key] end
    local width = 0
    for _, codepoint in utf8.codes(text) do width += codepoint < 128 and 7.5 or 14 end
    width = math.ceil(width + 4)
    if icon ~= "-" then width += 24 end
    local x = width / 2 + (icon == "left" and 10 or icon == "right" and -10 or 0)
    local svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' .. width * 3 .. '" height="84" viewBox="0 0 ' .. width .. ' 28"><text x="' .. x .. '" y="14" text-anchor="middle" dominant-baseline="central" font-family="Microsoft YaHei, sans-serif" font-size="13" fill="' .. (dark and "#e5e5e5" or "#353535") .. '">' .. xml(text) .. '</text></svg>'
    local result = { url = 'url("data:image/svg+xml;base64,' .. tern.base64.encode(svg) .. '")', width = width }
    images[key] = result
    return result
end

local values = {
    ["sqlite.location"] = {remember = "记住上次位置", always = "始终使用指定文件夹", session = "本次启动期间记住位置"},
    ["sqlite.wrap"] = {never = "不换行", word = "按单词换行", character = "按字符换行", whitespace = "按空白符换行"},
    ["sqlite.quotes"] = {double = "双引号，标准 SQL", grave = "反引号，MySQL 风格", brackets = "方括号，SQL Server 风格", square = "方括号，SQL Server 风格"},
}

local function addLabel(rules, page, definition, text)
    if not text then return end
    local selector = root(page) .. definition.selector
    local light = labelImage(text, false, definition.icon)
    local dark = labelImage(text, true, definition.icon)
    table.insert(rules, selector .. '{font-size:0!important;position:relative;min-width:' .. (light.width + 24) .. 'px;min-height:28px;background-image:light-dark(' .. light.url .. ',' .. dark.url .. ');background-size:' .. light.width .. 'px 28px;background-position:center;background-repeat:no-repeat;}')
    if definition.icon ~= "-" then
        table.insert(rules, selector .. ' > .ico{position:absolute;' .. (definition.icon == "right" and 'right:10px;' or 'left:10px;') .. 'top:50%;transform:translateY(-50%);}')
    end
end

local fixedCache = {}
local buttons0936 = {
    general = {
        {2, 1, 3, "每次询问"},
        {2, 4, 1, "留在当前页"},
        {2, 4, 2, "切换标签页"},
        {2, 4, 3, "循环切换"},
    },
    appearance = {
        {4, 1, 5, "停靠"},
        {6, 3, 1, "随机"},
        {6, 3, 2, "冲击波"},
        {6, 3, 3, "点阵"},
        {6, 3, 4, "网点"},
    },
    hosts = {
        {5, 1, 2, "自托管"},
    },
}

local function fixed(page, remap, with0936, remap0938)
    if fixedCache[page] then return fixedCache[page] end
    local rules = {}
    for _, definition in ipairs(pages[page] or {}) do
        if definition.mode == "fixed" then
            if remap then
                local changed = table.clone(definition)
                changed.selector = remap(page, definition.selector)
                if changed.selector then addLabel(rules, page, changed, labels[definition.source]) end
            else
                addLabel(rules, page, definition, labels[definition.source])
            end
        end
    end
    if remap and page == "advanced" then
        addLabel(rules, page, {
            selector = "section:nth-of-type(1)>div:nth-of-type(1)>div:nth-of-type(5)>div:nth-of-type(2)>div:nth-of-type(1)>button:nth-of-type(1)",
            icon = "-",
        }, "跟随显示器")
    end
    local buttonSelector = "section:nth-of-type(%d)>div:nth-of-type(1)>div:nth-of-type(%d)>div:nth-of-type(2)>div:nth-of-type(1)>button:nth-of-type(%d)"
    if with0936 then
        for _, item in ipairs(buttons0936[page] or {}) do
            local section, row, button, caption = table.unpack(item)
            local selector = string.format(buttonSelector, section, row, button)
            if remap0938 then selector = remap0938(page, selector) end
            if selector then addLabel(rules, page, { selector = selector, icon = "-" }, caption) end
        end
    end
    if remap0938 and page == "general" then
        for button, caption in ipairs({ "自动安排", "右侧", "下方" }) do
            addLabel(rules, page, { selector = string.format(buttonSelector, 1, 3, button), icon = "-" }, caption)
        end
    end
    local css = table.concat(rules, "\n")
    fixedCache[page] = css
    return css
end

local function live(page, snapshot, cx, remap)
    snapshot = snapshot or ""
    local lines = {}
    for line in snapshot:gmatch("[^\r\n]+") do table.insert(lines, line) end
    local rows = {}
    if lines[1] == page then
        for index = 2, #lines do
            local row = fields(lines[index])
            if #row >= 3 then rows[row[1] .. "\t" .. row[2]] = row end
        end
    end
    local settingValues = {}
    for name in pairs(values) do settingValues[name] = cx.settings:get(name) end
    local key = page .. "\n" .. snapshot .. tern.json.encode(settingValues)
    if cachedKey == key then return cachedCss end
    local rules = {}
    for target, definitions in pairs(pages) do
        for _, definition in ipairs(definitions) do
            if values[definition.mode] then
                addLabel(rules, target, definition, values[definition.mode][settingValues[definition.mode]])
            elseif definition.mode == "live" and target == page then
                local row = rows[definition.row]
                local source = row and row[definition.item + 2]
                if source and labels[source] then
                    local changed = table.clone(definition)
                    if remap then changed.selector = remap(page, definition.selector) end
                    if changed.selector then addLabel(rules, target, changed, labels[source]) end
                end
            end
        end
    end
    local hints = {
        ["agent-4"] = "section:nth-of-type(4) > .pf-rows > .pf-row:first-child .h",
        ["agent-5"] = "section:nth-of-type(5) > .pf-rows > .pf-row:first-child .h",
        ["agent-6"] = "section:nth-of-type(6) > .pf-rows > .pf-row:first-child .h",
        ["git-try"] = "section:nth-of-type(9) > .pf-rows > .pf-row:nth-of-type(2) .h",
        ["git-empty"] = "section:nth-of-type(13) > .pf-rows > .pf-status > span",
        ["update-status"] = "section:nth-of-type(8) .tn-up-say",
        ["omp-status"] = "section:nth-of-type(9) .tn-up-say",
        ["ovnfs-status"] = "section:nth-of-type(10) .tn-up-say",
        ["abkit-status"] = "section:nth-of-type(11) .tn-up-say",
    }
    for name, relative in pairs(hints) do
        local hint = rows["@hint\t" .. name]
        if hint then
            local selector = root(page) .. (remap and remap(page, relative) or relative)
            local wrapping = name:match("%-status$") and 'nowrap' or 'normal'
            table.insert(rules, selector .. '{font-size:0!important;white-space:' .. wrapping .. ';}')
            table.insert(rules, selector .. '::before{content:' .. tern.json.encode(hint[3]) .. ';font-size:12px;white-space:' .. wrapping .. ';display:inline-block;}')
        end
    end
    cachedKey = key
    cachedCss = table.concat(rules, "\n")
    return cachedCss
end

return { scope = scope, fixed = fixed, live = live, addLabel = addLabel }
