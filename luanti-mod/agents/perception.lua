local M = {}

function M.read(entity)
    local pos = entity.object:get_pos()
    local nearby = {}
    for _, object in ipairs(minetest.get_objects_inside_radius(pos, 5)) do
        local lua_entity = object:get_luaentity()
        if lua_entity and lua_entity.name == "ai_civilization:villager" and lua_entity.agent_id ~= entity.agent_id then
            table.insert(nearby, {
                id = lua_entity.agent_id,
                name = lua_entity.agent_name,
                dist = vector.distance(pos, object:get_pos()),
                trust = 0,
                skills = lua_entity.skills or {},
            })
        end
    end
    return {
        nearby_agents = nearby,
        nearby_nodes = {},
        town_stockpile = {
            food = ai_civilization.stockpile.food,
            wood = ai_civilization.stockpile.wood,
            stone = ai_civilization.stockpile.stone,
        },
        active_laws = ai_civilization.active_laws,
    }
end

return M
