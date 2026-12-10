local M = {}

function M.trigger(event_name)
    if event_name == "drought" then
        ai_civilization.set_stockpile("food", 0)
        if ai_civilization.report_town_crisis then
            ai_civilization.report_town_crisis(
                "granary_empty",
                "drought_" .. tostring(minetest.get_day_count())
            )
        end
        ai_civilization.log_event("A drought devastated the harvest.")
        return true
    elseif event_name == "resource_drop" then
        ai_civilization.set_stockpile("food", ai_civilization.stockpile.food + 20)
        ai_civilization.set_stockpile("wood", ai_civilization.stockpile.wood + 20)
        ai_civilization.log_event("A resource drop replenished town stores.")
        return true
    elseif event_name == "wolf_raid" then
        local target = ai_civilization.entities[1]
        if target and target.object and minetest.registered_entities["mobs_mc:wolf"] then
            minetest.add_entity(target.object:get_pos(), "mobs_mc:wolf")
        end
        ai_civilization.log_event("A wolf raid threatened the settlement.")
        return true
    end
    return false
end

return M
