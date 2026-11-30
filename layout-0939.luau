local controls = require("./settings-controls")
local pages = {}

local function styles(page)
    if not next(pages) then
        local source = tern.fs.read(tern.plugin.dir .. "/compat/0.9.39/settings.tsv", 1024 * 1024)
        for line in source:gmatch("[^\r\n]+") do
            local name, role, selector, text = line:match("^([^\t]+)\t([^\t]+)\t([^\t]+)\t(.+)$")
            if name then
                pages[name] = pages[name] or {}
                table.insert(pages[name], {role, selector, text})
            end
        end
    end
    local rules = {}
    local root = controls.scope(page) .. ".pf-doc > "
    for _, entry in ipairs(pages[page] or {}) do
        local role, selector, text = table.unpack(entry)
        if role == "button" or role == "button-left" or role == "button-right" then
            local icon = role:match("^button%-(.+)$") or "-"
            controls.addLabel(rules, page, {selector = selector, icon = icon}, text)
        elseif role == "merged" then
            table.insert(rules, root .. selector .. "{display:none;}")
        else
            local target = root .. selector
            local width = role == "help" and "max-width:360px;" or ""
            local size = role == "title" and 20 or role == "heading" and 14 or role == "label" and 13 or 12
            table.insert(rules, target .. "{font-size:0!important;" .. width .. "}")
            if role == "note" then
                table.insert(rules, target .. " > .pf-fn-row{display:none;}")
            end
            table.insert(rules, target .. "::before{content:" .. tern.json.encode(text) .. ";font-size:" .. size .. "px;display:inline-block;line-height:1.45;white-space:normal;}")
        end
    end
    return table.concat(rules, "\n")
end

return { styles = styles }
