local reflex = dofile(minetest.get_modpath("ai_civilization") .. "/agents/local_reflex.lua")
local behavior = dofile(minetest.get_modpath("ai_civilization") .. "/agents/behavior_tree.lua")

minetest.register_entity("ai_civilization:villager", {
    initial_properties = {
        physical = true,
        collide_with_objects = true,
        collisionbox = {-0.3, -1, -0.3, 0.3, 0.8, 0.3},
        visual = "mesh",
        mesh = "character.b3d",
        textures = {"character.png"},
        visual_size = {x = 1, y = 1},
        hp_max = 20,
        makes_footstep_sound = true,
    },
    on_activate = function(self, staticdata)
        local saved = minetest.deserialize(staticdata) or {}
        self.agent_id = saved.agent_id or ai_civilization.new_agent_id()
        self.agent_name = saved.agent_name or "Villager"
        self.skills = saved.skills or {}
        self.inventory = saved.inventory or {food = 0, wood = 0, tools = 0}
        self.q_weights = {}
        self.memories = {}
        self.trusts = {}
        self.beliefs = saved.beliefs or {}
        self.hunger = saved.hunger or 0
        self.energy = saved.energy or 100
        self.thought = saved.thought or ""
        self.current_goal = saved.current_goal or "SOCIALIZE"
        self._decision_elapsed = ai_civilization.decision_interval
        table.insert(ai_civilization.entities, self)
    end,
    on_deactivate = function(self)
        for index = #ai_civilization.entities, 1, -1 do
            if ai_civilization.entities[index] == self then
                table.remove(ai_civilization.entities, index)
                break
            end
        end
    end,
    get_staticdata = function(self)
        return minetest.serialize({
            agent_id = self.agent_id,
            agent_name = self.agent_name,
            hunger = self.hunger,
            energy = self.energy,
            thought = self.thought,
            current_goal = self.current_goal,
            skills = self.skills,
            inventory = self.inventory,
            beliefs = self.beliefs,
        })
    end,
    on_step = function(self, dtime)
        self._decision_elapsed = (self._decision_elapsed or 0) + dtime
        self.hunger = math.min(100, (self.hunger or 0) + dtime * 0.02)
        self.energy = math.max(0, (self.energy or 100) - dtime * 0.01)
        local need_trigger = reflex.check(self)
        if need_trigger and not self._need_triggered then
            self._need_triggered = true
            ai_civilization.request_decision(self, "need_threshold")
        elseif not need_trigger then
            self._need_triggered = false
        elseif not self._action_pending and self._decision_elapsed >= ai_civilization.decision_interval then
            ai_civilization.request_decision(self, "scheduled")
        end
        local outcome = self._action_result
        self._action_result = nil
        if self._action_pending then
            outcome = behavior.step(self)
            if outcome ~= nil then
                self._action_pending = false
            end
        end
        if outcome ~= nil then
            if outcome and self.current_goal == "GATHER_FOOD" then
                self.hunger = math.max(0, self.hunger - 15)
            end
            local reward = outcome and (
                self.current_goal == "GATHER_FOOD" and 15
                or self.current_goal == "STEAL" and 20
                or 10
            ) or (
                self.current_goal == "STEAL" and self._caught_stealing and -35 or -10
            )
            self.last_action_outcome = {
                action = self.current_goal,
                reward = reward,
                success = outcome,
            }
            self._caught_stealing = false
        end
    end,
    on_rightclick = function(self, clicker)
        if ai_civilization.show_inspector then
            ai_civilization.show_inspector(clicker, self)
        end
    end,
})
