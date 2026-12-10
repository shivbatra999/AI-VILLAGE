local M = {}

function M.show(player)
    local lines = {}
    for index = 1, math.min(8, #ai_civilization.chronicle) do
        table.insert(lines, minetest.formspec_escape(ai_civilization.chronicle[index].message))
    end
    local form = "formspec_version[4]size[9,6]textarea[0.4,0.4;8.2,5.2;feed;Recent events;"
        .. table.concat(lines, "\n") .. "]"
    minetest.show_formspec(player:get_player_name(), "ai_civilization:chronicle", form)
end

return M
