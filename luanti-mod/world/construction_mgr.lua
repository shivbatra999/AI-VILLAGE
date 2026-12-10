local M = {}

local function hut_nodes(origin)
    local wood = minetest.registered_nodes["mcl_core:wood"] and "mcl_core:wood"
        or minetest.registered_nodes["default:wood"] and "default:wood"
    if not wood then
        return nil, "No supported wood node is registered."
    end
    local blocks = {}
    for _, offset in ipairs({
        {x = 0, z = 0},
        {x = 1, z = 0},
        {x = 0, z = 1},
        {x = 1, z = 1},
    }) do
        for y = 0, 1 do
            table.insert(blocks, {
                pos = {x = offset.x, y = y, z = offset.z},
                name = wood,
            })
        end
    end
    for x = 0, 1 do
        for z = 0, 1 do
            table.insert(blocks, {
                pos = {x = x, y = 2, z = z},
                name = wood,
            })
        end
    end
    return blocks
end

function M.build_hut(origin)
    local blueprint, err = hut_nodes(origin)
    if not blueprint then
        return false, err
    end
    for _, block in ipairs(blueprint) do
        local position = vector.add(origin, block.pos)
        local node = minetest.get_node_or_nil(position)
        if not node then
            return false, "Shelter location is not loaded."
        end
        if minetest.is_protected(position, "") then
            return false, "Shelter intersects a protected area."
        end
        if not minetest.registered_nodes[node.name].buildable_to then
            return false, "Shelter location is occupied."
        end
    end
    for _, block in ipairs(blueprint) do
        minetest.set_node(vector.add(origin, block.pos), {name = block.name})
    end
    return true
end

function M.place_blueprint(origin, blueprint)
    for _, block in ipairs(blueprint.blocks or {}) do
        local pos = vector.add(origin, block.pos)
        if minetest.get_node_or_nil(pos) and minetest.is_protected(pos, "") then
            return false, "Blueprint intersects a protected area."
        end
    end
    for _, block in ipairs(blueprint.blocks or {}) do
        minetest.set_node(vector.add(origin, block.pos), {name = block.name})
    end
    return true
end

return M
