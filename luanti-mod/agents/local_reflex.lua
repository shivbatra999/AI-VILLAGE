local M = {}

function M.check(entity)
    if entity.hunger >= 90 then
        return "critical_hunger"
    end
    if entity.energy <= 10 then
        return "exhaustion"
    end
    return nil
end

return M
