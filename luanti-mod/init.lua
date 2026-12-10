dofile(minetest.get_modpath("ai_civilization") .. "/config.lua")
dofile(minetest.get_modpath("ai_civilization") .. "/world/town_blackboard.lua")
ai_civilization.construction = dofile(minetest.get_modpath("ai_civilization") .. "/world/construction_mgr.lua")
local perception = dofile(minetest.get_modpath("ai_civilization") .. "/agents/perception.lua")
local behavior = dofile(minetest.get_modpath("ai_civilization") .. "/agents/behavior_tree.lua")
dofile(minetest.get_modpath("ai_civilization") .. "/agents/entity_def.lua")
local inspector = dofile(minetest.get_modpath("ai_civilization") .. "/ui/mind_inspector.lua")
local chronicle = dofile(minetest.get_modpath("ai_civilization") .. "/ui/chronicle_feed.lua")
local spectator = dofile(minetest.get_modpath("ai_civilization") .. "/ui/spectator_hud.lua")
local event_mgr = dofile(minetest.get_modpath("ai_civilization") .. "/world/event_mgr.lua")
local http = minetest.request_http_api()
local last_reflection_day = -1

if not http then
    minetest.log("error", "[ai_civilization] HTTP unavailable. Add ai_civilization to secure.http_mods.")
end

ai_civilization.show_inspector = inspector.show

local function current_sim_time()
    local time = minetest.get_timeofday() * 24
    return string.format("Day %d, %02d:%02d", minetest.get_day_count() + 1, math.floor(time), math.floor((time % 1) * 60))
end

local function apply_response(entity, response)
    if not entity.object or entity.object:get_pos() == nil then
        return
    end
    entity.thought = response.thought or ""
    entity.target = response.target
    entity.current_goal = response.action or "SOCIALIZE"
    entity.skills = response.updated_skills or entity.skills or {}
    entity.q_weights = response.updated_q_weights or {}
    entity.memories = response.memories or {}
    entity.trusts = response.trusts or {}
    entity.beliefs = response.beliefs or {}
    behavior.start(entity, entity.current_goal, entity.target, response.proposed_law_id)
    if response.dialogue and response.dialogue ~= "" then
        minetest.chat_send_all("<" .. entity.agent_name .. "> " .. response.dialogue)
    end
end

local function get_lod_tier(entity)
    local players = minetest.get_connected_players()
    if #players == 0 then
        return "BACKGROUND"
    end
    local player_pos = players[1]:get_pos()
    local entity_pos = entity.object:get_pos()
    if vector.distance(player_pos, entity_pos) > ai_civilization.lod_radius then
        return "BACKGROUND"
    end
    return "ACTIVE_CAMERA"
end

local function post_to_backend(path, payload)
    if not http then
        minetest.log("warning", "[ai_civilization] HTTP unavailable for " .. path)
        return
    end
    http.fetch({
        url = ai_civilization.api_url .. path,
        method = "POST",
        extra_headers = {"Content-Type: application/json"},
        data = minetest.write_json(payload),
        timeout = 8,
    }, function(result)
        if not result.succeeded or result.code < 200 or result.code >= 300 then
            minetest.log("warning", "[ai_civilization] Backend request failed for " .. path .. ": " .. tostring(result.code))
        end
    end)
end

ai_civilization.report_social_event = function(observer_id, target_id, event_type, event_id)
    post_to_backend("/agent/event", {
        event_type = event_type,
        observer_id = observer_id,
        target_id = target_id,
        day = minetest.get_day_count(),
        event_id = event_id,
    })
end

ai_civilization.report_town_crisis = function(event_type, event_id)
    post_to_backend("/town/crisis", {
        event_type = event_type,
        day = minetest.get_day_count(),
        event_id = event_id,
    })
end

ai_civilization.propose_law = function(agent_id, rule_text)
    post_to_backend("/town/charter", {
        proposed_by = agent_id,
        rule_text = rule_text,
    })
end

local function report_gossip(observer_id, source_id)
    if not http then
        return
    end
    http.fetch({
        url = ai_civilization.api_url .. "/agent/gossip",
        method = "POST",
        extra_headers = {"Content-Type: application/json"},
        data = minetest.write_json({
            observer_id = observer_id,
            source_id = source_id,
            day = minetest.get_day_count(),
        }),
        timeout = 5,
    }, function(result)
        if not result.succeeded or result.code ~= 200 then
            minetest.log("warning", "[ai_civilization] Gossip update failed: " .. tostring(result.code))
        end
    end)
end

ai_civilization.request_decision = function(entity, reason)
    if not http or entity._request_pending then
        return
    end
    entity._request_pending = true
    entity._decision_elapsed = 0
    local observed = {}
    local current_perception = perception.read(entity)
    entity._known_agents = entity._known_agents or {}
    for _, nearby in ipairs(current_perception.nearby_agents) do
        observed[nearby.id] = true
        if not entity._known_agents[nearby.id] then
            report_gossip(entity.agent_id, nearby.id)
        end
    end
    entity._known_agents = observed
    local payload = {
        agent_id = entity.agent_id,
        name = entity.agent_name,
        sim_time = current_sim_time(),
        lod_tier = get_lod_tier(entity),
        needs = {hunger = entity.hunger, energy = entity.energy, health = entity.object:get_hp()},
        skills = entity.skills or {},
        last_action_outcome = entity.last_action_outcome,
        perception = current_perception,
        trigger = reason,
    }
    http.fetch({
        url = ai_civilization.api_url .. "/agent/decide",
        method = "POST",
        extra_headers = {"Content-Type: application/json"},
        data = minetest.write_json(payload),
        timeout = 15,
    }, function(result)
        entity._request_pending = false
        if result.succeeded and result.code == 200 then
            local response = minetest.parse_json(result.data)
            if response then
                entity.last_action_outcome = nil
                minetest.after(0, function()
                    apply_response(entity, response)
                end)
            else
                minetest.log("error", "[ai_civilization] Backend returned invalid JSON.")
            end
        else
            minetest.log("warning", "[ai_civilization] Decision request failed: " .. tostring(result.code))
        end
    end)
end

minetest.register_chatcommand("ai_spawn", {
    params = "[name]",
    description = "Spawn an autonomous villager.",
    privs = {server = true},
    func = function(_, param)
        local name = param ~= "" and param or ("Villager " .. tostring(#ai_civilization.entities + 1))
        local player = minetest.get_player_by_name(_)
        if not player then
            return false, "Run this command in-game."
        end
        local pos = player:get_pos()
        local object = minetest.add_entity(vector.add(pos, {x = 2, y = 0, z = 0}), "ai_civilization:villager")
        if object then
            local entity = object:get_luaentity()
            entity.agent_name = name
            entity.agent_id = ai_civilization.new_agent_id()
            ai_civilization.log_event(name .. " joined the settlement.")
            return true, "Spawned " .. name .. "."
        end
        return false, "Could not spawn villager."
    end,
})

minetest.register_chatcommand("ai_inspect", {
    description = "Show the recent civilization chronicle.",
    func = function(name)
        local player = minetest.get_player_by_name(name)
        if player then
            chronicle.show(player)
        end
    end,
})

minetest.register_chatcommand("ai_controls", {
    description = "Open god-mode simulation controls.",
    privs = {server = true},
    func = function(name)
        local player = minetest.get_player_by_name(name)
        if player then
            spectator.show_controls(player)
        end
    end,
})

minetest.register_on_player_receive_fields(function(player, formname, fields)
    if formname ~= "ai_civilization:controls" then
        return false
    end
    local event_name = fields.event_drought and "drought"
        or fields.event_wolf_raid and "wolf_raid"
        or fields.event_resource_drop and "resource_drop"
    if event_name then
        event_mgr.trigger(event_name)
        return true
    end
    if fields.set_time_speed then
        local speed = tonumber(fields.time_speed)
        if not speed or speed < 0 or speed > 360 then
            minetest.chat_send_player(player:get_player_name(), "Time speed must be from 0 to 360.")
        else
            minetest.settings:set("time_speed", tostring(speed))
            minetest.chat_send_player(player:get_player_name(), "Time speed set to " .. tostring(speed) .. ".")
        end
        return true
    end
    return false
end)

minetest.register_on_joinplayer(function(player)
    spectator.enable(player)
end)

minetest.register_on_player_hpchange(function(_, hp_change)
    return 0
end, true)

minetest.register_globalstep(function(dtime)
    local day = minetest.get_day_count()
    if http and day ~= last_reflection_day and minetest.get_timeofday() >= 18.5 / 24 then
        last_reflection_day = day
        http.fetch({
            url = ai_civilization.api_url .. "/reflection/nightly",
            method = "POST",
            extra_headers = {"Content-Type: application/json"},
            data = "{}",
            timeout = 30,
        }, function(result)
            if not result.succeeded or result.code ~= 200 then
                minetest.log("warning", "[ai_civilization] Nightly reflection failed: " .. tostring(result.code))
            else
                minetest.log("action", "[ai_civilization] Nightly reflection completed.")
            end
        end)
    end
end)

minetest.register_on_mods_loaded(function()
    minetest.log("action", "[ai_civilization] Mod loaded. Spawn villagers with /ai_spawn.")
end)
