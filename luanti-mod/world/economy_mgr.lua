local M = {}

function M.record_trade(amount)
    ai_civilization.set_stockpile("food", ai_civilization.stockpile.food + (amount or 0))
    ai_civilization.log_event("A trade changed the town food stockpile.")
end

function M.is_scarce(resource)
    return (ai_civilization.stockpile[resource] or 0) < 10
end

return M
