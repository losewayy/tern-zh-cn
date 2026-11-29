local rowPattern = "section:nth%-of%-type%((%d+)%)>div:nth%-of%-type%(1%)>div:nth%-of%-type%((%d+)%)"
local sectionPattern = "section:nth%-of%-type%((%d+)%)"

-- Keyboard offsets are from 0.9.23, the other offsets are from 0.9.36.
local function keyboardRow(section, row)
    if section == 5 then
        if row >= 32 then return row + 4 end
        if row >= 18 then return row + 3 end
    elseif section == 6 and row >= 40 then
        return row + 1
    elseif section == 8 then
        if row == 27 or row == 61 then return nil end
        if row >= 138 then return row + 3 end
        if row >= 99 or row == 60 or (row >= 17 and row <= 26) then return row + 1 end
    elseif section == 11 then
        if row == 13 then return 16 end
        if row >= 14 and row <= 16 then return row - 1 end
    elseif section == 13 then
        if row == 10 then return 13 end
        if row == 50 then return 2 end
        if (row >= 2 and row <= 9) or (row >= 13 and row <= 49) then return row + 1 end
    elseif section == 14 then
        if row == 22 then return nil end
        if (row >= 15 and row <= 21) or row >= 28 then return row + 1 end
    end
    return row
end

local function selector(page, source)
    if page ~= "general" and page ~= "appearance" and page ~= "keyboard" then return source end
    local removed = false
    local result, rows = source:gsub(rowPattern, function(section, row)
        local s, r = tonumber(section), tonumber(row)
        if page == "general" then
            if s == 2 then
                s, r = 1, r + (r == 1 and 1 or 2)
            elseif s > 2 then
                s -= 1
            end
        elseif page == "appearance" then
            if s == 1 then
                r += 1
            elseif s == 2 then
                if r == 1 then s = 1
                elseif r >= 13 then removed = true
                else r -= 1 end
            end
        else
            r = keyboardRow(s, r)
            if not r then removed = true end
        end
        if removed then return "" end
        return "section:nth-of-type(" .. s .. ")>div:nth-of-type(1)>div:nth-of-type(" .. r .. ")"
    end)
    if removed then return nil end
    if rows == 0 and page == "general" then
        result = result:gsub(sectionPattern, function(section)
            local s = tonumber(section)
            if s == 1 then removed = true end
            return "section:nth-of-type(" .. (s - 1) .. ")"
        end)
    end
    if not removed then return result end
    return nil
end

return { selector = selector }
