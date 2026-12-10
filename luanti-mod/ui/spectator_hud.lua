local M = {}

function M.enable(player)
    local name = player:get_player_name()
    local privileges = minetest.get_player_privs(name)
    privileges.fly = true
    privileges.noclip = true
    privileges.fast = true
    minetest.set_player_privs(name, privileges)
    player:set_properties({visual_size = {x = 0, y = 0}})
    player:set_nametag_attributes({color = {a = 0, r = 0, g = 0, b = 0}})
    player:hud_set_flags({healthbar = false, breathbar = false, wielditem = false})
    player:set_hp(20)
end

function M.show_controls(player)
    local form = "formspec_version[4]size[7,4]label[0.5,0.4;Spectator controls]"
        .. "button[0.5,1.1;2,0.8;event_drought;Drought]"
        .. "button[2.6,1.1;2,0.8;event_wolf_raid;Wolf raid]"
        .. "button[4.7,1.1;2,0.8;event_resource_drop;Resource drop]"
        .. "field[0.8,3;2.5,0.8;time_speed;Time speed;72]"
        .. "button[3.5,2.6;2,0.8;set_time_speed;Apply speed]"
    minetest.show_formspec(player:get_player_name(), "ai_civilization:controls", form)
end

return M
