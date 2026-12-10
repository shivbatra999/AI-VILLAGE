local storage = ai_civilization.storage
local defaults = {food = 8, wood = 34, stone = 12}
ai_civilization.stockpile = {}
for resource, initial in pairs(defaults) do
    local stored = storage:get_string("stockpile_" .. resource)
    if stored == "" then
        storage:set_int("stockpile_" .. resource, initial)
        stored = tostring(initial)
    end
    ai_civilization.stockpile[resource] = tonumber(stored) or initial
end

function ai_civilization.set_stockpile(resource, amount)
    if ai_civilization.stockpile[resource] == nil then
        error("Unknown stockpile resource: " .. tostring(resource))
    end
    local value = math.max(0, math.floor(amount))
    ai_civilization.stockpile[resource] = value
    storage:set_int("stockpile_" .. resource, value)
end

ai_civilization.active_laws = {}
