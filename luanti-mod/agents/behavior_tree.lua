local M = {}

local RESOURCE_SEARCH_RADIUS = 24

local function closest_node(pos, names)
    local offset = RESOURCE_SEARCH_RADIUS
    local nodes = minetest.find_nodes_in_area(
        vector.add(pos, {x = -offset, y = -offset, z = -offset}),
        vector.add(pos, {x = offset, y = offset, z = offset}),
        names
    )
    local closest
    local closest_distance
    for _, node in ipairs(nodes) do
        local distance = vector.distance(pos, node)
        if not closest_distance or distance < closest_distance then
            closest = node
            closest_distance = distance
        end
    end
    return closest
end

local function find_path(pos, goal)
    local destination = vector.round(goal)
    local path = minetest.find_path(pos, destination, RESOURCE_SEARCH_RADIUS, 1, 1, "A*")
    if path and #path > 0 then
        return path
    end
    return nil
end

local function find_harvest_target(entity, action)
    local pos = entity.object:get_pos()
    if action == "GATHER_FOOD" then
        local target = closest_node(pos, {"farming:wheat_8", "mcl_farming:wheat_7"})
        return target, "food"
    elseif action == "GATHER_WOOD" then
        local target = closest_node(pos, {"group:tree"})
        return target, "wood"
    end
    return nil, nil
end

local function harvest(entity)
    local target = entity._target_node
    if not target or vector.distance(entity.object:get_pos(), target) > 2.5 then
        return false
    end
    local node = minetest.get_node_or_nil(target)
    if not node then
        return false
    end
    local resource = entity._target_resource
    if minetest.is_protected(target, "") then
        return false
    end
    if resource == "food" and node.name ~= "farming:wheat_8" and node.name ~= "mcl_farming:wheat_7" then
        return false
    end
    if resource == "wood" and minetest.get_item_group(node.name, "tree") == 0 then
        return false
    end
    minetest.remove_node(target)
    local skill = (entity.skills or {})[resource == "food" and "farming" or "woodcutting"] or 1
    local amount = math.max(1, math.floor(skill))
    ai_civilization.set_stockpile(resource, ai_civilization.stockpile[resource] + amount)
    ai_civilization.log_event(entity.agent_name .. " gathered " .. resource .. ".")
    return true
end

function M.start(entity, action, target, proposed_law_id)
    entity.current_goal = action
    entity.target = target
    entity._path = nil
    entity._target_node = nil
    entity._target_resource = nil
    entity._action_pending = false
    entity._action_result = nil
    if action == "GATHER_FOOD" or action == "GATHER_WOOD" then
        local node, resource = find_harvest_target(entity, action)
        if not node then
            entity._action_result = false
            return false
        end
        entity._target_node = node
        entity._target_resource = resource
        entity._path = find_path(entity.object:get_pos(), node)
        entity._path_index = 1
        entity._action_pending = entity._path ~= nil
        if not entity._action_pending then
            entity._action_result = false
        end
        return entity._action_pending
    end
    if action == "BUILD_SHELTER" then
        if ai_civilization.stockpile.wood < 12 then
            entity._action_result = false
            return false
        end
        local position = vector.round(entity.object:get_pos())
        local ok, err = ai_civilization.construction.build_hut(position)
        if not ok then
            minetest.log("warning", "[ai_civilization] Shelter placement failed: " .. tostring(err))
            entity._action_result = false
            return false
        end
        ai_civilization.set_stockpile("wood", ai_civilization.stockpile.wood - 12)
        ai_civilization.log_event(entity.agent_name .. " built a shelter.")
        entity._action_result = true
        return true
    end
    if action == "SOCIALIZE" then
        entity._action_result = true
        return true
    end
    if action == "STEAL" then
        if ai_civilization.stockpile.food <= 0 then
            entity._action_result = false
            return false
        end
        local witnesses = {}
        for _, object in ipairs(minetest.get_objects_inside_radius(entity.object:get_pos(), 5)) do
            local nearby = object:get_luaentity()
            if nearby and nearby.name == "ai_civilization:villager" and nearby ~= entity then
                table.insert(witnesses, nearby)
            end
        end
        if #witnesses > 0 then
            entity._caught_stealing = true
            local event_id = ai_civilization.new_event_id("theft", entity.agent_id)
            for _, witness in ipairs(witnesses) do
                if ai_civilization.report_social_event then
                    ai_civilization.report_social_event(
                        witness.agent_id,
                        entity.agent_id,
                        "witnessed_theft",
                        event_id
                    )
                end
            end
            ai_civilization.log_event(entity.agent_name .. " was caught stealing.")
            entity._action_result = false
            return false
        end
        ai_civilization.set_stockpile("food", ai_civilization.stockpile.food - 1)
        entity.inventory.food = entity.inventory.food + 1
        if ai_civilization.stockpile.food == 0 and ai_civilization.report_town_crisis then
            ai_civilization.report_town_crisis("granary_empty")
        end
        ai_civilization.log_event(entity.agent_name .. " stole food from the shared stores.")
        entity._action_result = true
        return true
    end
    if action == "TRADE" then
        if entity.inventory.food < 1 or ai_civilization.stockpile.wood < 1 then
            entity._action_result = false
            return false
        end
        entity.inventory.food = entity.inventory.food - 1
        entity.inventory.wood = entity.inventory.wood + 1
        ai_civilization.set_stockpile("food", ai_civilization.stockpile.food + 1)
        ai_civilization.set_stockpile("wood", ai_civilization.stockpile.wood - 1)
        ai_civilization.log_event(entity.agent_name .. " traded food for wood.")
        entity._action_result = true
        return true
    end
    if action == "CRAFT_TOOLS" then
        if entity.inventory.wood < 2 then
            entity._action_result = false
            return false
        end
        entity.inventory.wood = entity.inventory.wood - 2
        entity.inventory.tools = entity.inventory.tools + 1
        ai_civilization.log_event(entity.agent_name .. " crafted a tool.")
        entity._action_result = true
        return true
    end
    if action == "PROPOSE_LAW" then
        if not proposed_law_id then
            entity._action_result = false
            return false
        end
        ai_civilization.log_event(entity.agent_name .. " proposed a town law.")
        entity._action_result = true
        return true
    end
    entity._action_result = false
    return false
end

function M.step(entity)
    if not entity._path then
        return nil
    end
    local path_node = entity._path[entity._path_index]
    if not path_node then
        local success = harvest(entity)
        entity._path = nil
        return success
    end
    local waypoint = {x = path_node.x, y = path_node.y, z = path_node.z}
    if vector.distance(entity.object:get_pos(), waypoint) <= 0.6 then
        entity._path_index = entity._path_index + 1
    else
        entity.object:move_to(waypoint, true)
    end
    return nil
end

return M
