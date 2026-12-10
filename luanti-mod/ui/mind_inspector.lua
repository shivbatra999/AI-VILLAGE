local M = {}

local function top_entries(values, limit, format_entry)
    local entries = {}
    for key, value in pairs(values or {}) do
        table.insert(entries, {key = key, value = value})
    end
    table.sort(entries, function(a, b)
        return a.value > b.value
    end)
    local lines = {}
    for index = 1, math.min(limit, #entries) do
        table.insert(lines, format_entry(entries[index]))
    end
    return lines
end

function M.show(player, entity)
    local name = minetest.formspec_escape(entity.agent_name or "Villager")
    local goal = minetest.formspec_escape(entity.current_goal or "None")
    local details = {
        "Hunger: " .. math.floor(entity.hunger or 0) .. "  Energy: " .. math.floor(entity.energy or 0),
        "Thought: " .. (entity.thought or "No recent thought."),
        "Learned Q-values:",
    }
    for _, line in ipairs(top_entries(entity.q_weights, 3, function(entry)
        return string.format("  %s: %.2f", entry.key, entry.value)
    end)) do
        table.insert(details, line)
    end
    table.insert(details, "Skills:")
    for _, line in ipairs(top_entries(entity.skills, 5, function(entry)
        return string.format("  %s: %.2f", entry.key, entry.value)
    end)) do
        table.insert(details, line)
    end
    table.insert(details, "Trust:")
    for _, line in ipairs(top_entries(entity.trusts, 5, function(entry)
        return string.format("  %s: %.2f", entry.key, entry.value)
    end)) do
        table.insert(details, line)
    end
    table.insert(details, "Recent memories:")
    for index = 1, math.min(5, #(entity.memories or {})) do
        table.insert(details, "  " .. entity.memories[index])
    end
    table.insert(details, "Core beliefs:")
    for index = 1, math.min(3, #(entity.beliefs or {})) do
        table.insert(details, "  " .. entity.beliefs[index])
    end
    local content = minetest.formspec_escape(table.concat(details, "\n"))
    local form = "formspec_version[4]size[10,8]label[0.4,0.4;" .. name .. "]"
        .. "label[0.4,0.9;Goal: " .. goal .. "]"
        .. "textarea[0.4,1.3;9.2,6.2;mind;Mind inspector;" .. content .. "]"
    minetest.show_formspec(player:get_player_name(), "ai_civilization:mind", form)
end

return M
