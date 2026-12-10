local modname = minetest.get_current_modname()
local storage = minetest.get_mod_storage()

ai_civilization = {
    api_url = minetest.settings:get("ai_civilization_api_url") or "http://127.0.0.1:8000",
    decision_interval = tonumber(minetest.settings:get("ai_civilization_decision_interval")) or 25,
    lod_radius = tonumber(minetest.settings:get("ai_civilization_lod_radius")) or 96,
    hunger_threshold = 70,
    storage = storage,
    entities = {},
    chronicle = {},
    event_sequence = 0,
}

function ai_civilization.new_event_id(prefix, owner)
    ai_civilization.event_sequence = ai_civilization.event_sequence + 1
    return table.concat({
        prefix,
        owner or "world",
        tostring(minetest.get_day_count()),
        tostring(minetest.get_us_time()),
        tostring(ai_civilization.event_sequence),
    }, "_")
end

function ai_civilization.new_agent_id()
    return "villager_" .. tostring(minetest.get_us_time())
end

function ai_civilization.log_event(message)
    table.insert(ai_civilization.chronicle, 1, {
        message = message,
        time = minetest.get_timeofday(),
    })
    while #ai_civilization.chronicle > 30 do
        table.remove(ai_civilization.chronicle)
    end
end
