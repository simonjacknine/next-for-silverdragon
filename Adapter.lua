local _, NS = ...
local Adapter = {}
NS.Adapter = Adapter

local MAX_ID, MAX_MOBS, MAX_MAPS = 2147483647, 256, 32
local MAX_COORDS, MAX_TOTAL = 128, 2048
local active
local hooked = setmetatable({}, {__mode="k"})

local function readable(v)
    return type(issecretvalue) ~= "function" or not issecretvalue(v)
end

local function integer(v)
    return readable(v) and type(v) == "number" and v >= 1 and v <= MAX_ID and v % 1 == 0
end

local function normalized(v)
    return readable(v) and type(v) == "number" and v >= 0 and v <= 1
end

local function safeName(raw)
    if not readable(raw) or type(raw) ~= "string" or #raw > 1024 then return end
    local name = raw:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""):match("^%s*(.-)%s*$")
    if name == "" or #name > 180 or name:find("[%c%[%];/|]") then return end
    if readable(UNKNOWN) and readable(UNKNOWNOBJECT) and name ~= UNKNOWN and name ~= UNKNOWNOBJECT then
        return name
    end
end

local function index(t, key)
    return t[key]
end

-- AceAddon modules can inherit methods. Keep an unexpected __index local.
local function field(t, key)
    if not readable(t) or type(t) ~= "table" then return nil end
    local ok, value = pcall(index, t, key)
    if ok and readable(value) then return value end
    return nil, true
end

local required = {"NameForMob", "GetData", "GetXY", "GetModule", "IterateRelevantMobs", "ShouldIgnoreMob"}
local function host()
    local addon = _G.SilverDragon
    if type(field(addon, "db")) ~= "table" then return end
    for _, key in ipairs(required) do
        if type(field(addon, key)) ~= "function" then return end
    end
    return addon
end

function Adapter.IsAvailable(ctx)
    local addon = host()
    if active and not rawequal(active.addon, addon) then active.cache = nil end
    return addon ~= nil
end

local function current(s)
    return s and active == s and s.ctx.IsCurrent() == true
end

local function invalidate(s, reason)
    if current(s) and readable(_G.SilverDragon) and rawequal(s.addon, _G.SilverDragon) then
        s.cache, s.changed = nil, true
        s.ctx.Invalidate(reason)
    end
end

-- FocusPoint has no CallbackHandler event. A secure post-hook is permanent,
-- so dispatch through the current session without retaining an old context.
local function observeFocus(s, overlay)
    s.overlay = overlay
    if not overlay or hooked[overlay] or type(hooksecurefunc) ~= "function"
        or type(field(overlay, "FocusPoint")) ~= "function" then return end
    local function changed()
        local session = active
        if current(session) and rawequal(session.overlay, overlay)
            and (not session.ctx.ZoneMode() or type(field(C_Map, "GetBestMapForUnit")) ~= "function") then
            invalidate(session, "focus")
        end
    end
    if pcall(hooksecurefunc, overlay, "FocusPoint", changed) then hooked[overlay] = true end
end

local function detach(s)
    if s.events then
        for _, name in ipairs(s.events) do pcall(s.unregister, s.owner, name) end
    end
    s.events, s.overlay, s.cache = nil, nil, nil
end

local function attach(s, addon)
    detach(s)
    s.addon, s.owner = addon, {}
    local owner = s.owner
    local register = field(addon, "RegisterCallback")
    s.unregister = field(addon, "UnregisterCallback")
    if type(register) == "function" and type(s.unregister) == "function" then
        s.events = {}
        local function changed()
            if s.owner == owner then invalidate(s, "catalogue") end
        end
        for _, name in ipairs({"Ready", "IgnoreChanged", "CustomChanged", "OptionsChanged"}) do
            if pcall(register, owner, name, changed) then s.events[#s.events+1] = name end
        end
    end
    local ok, overlay = pcall(addon.GetModule, addon, "Overlay", true)
    if ok and readable(overlay) and type(overlay) == "table" then observeFocus(s, overlay) end
end

function Adapter.OnDisable(ctx)
    local s = active
    if s and (not ctx or s.ctx == ctx) then
        active = nil
        detach(s)
    end
end

function Adapter.OnEnable(ctx)
    local addon = host()
    if not addon or not ctx or type(ctx.IsCurrent) ~= "function" or not ctx.IsCurrent()
        or type(ctx.ZoneMode) ~= "function" or type(ctx.Invalidate) ~= "function" then return false end
    Adapter.OnDisable()
    active = {ctx=ctx, revision=0}
    attach(active, addon)
    return true
end

local function addPoints(scan, row, data, map, coords)
    if not readable(coords) or type(coords) ~= "table" then return true end
    for i = 1, math.min(scan.remaining, MAX_COORDS) do
        local coord = rawget(coords, i)
        if readable(coord) and coord == nil then break end
        scan.remaining = scan.remaining - 1
        if integer(coord) then
            local allowed = true
            if scan.gate then
                local ok, met = pcall(scan.gate, scan.addon, data, map, coord)
                if not ok then return false end
                allowed = readable(met) and met
            end
            if allowed then
                local ok, x, y = pcall(scan.addon.GetXY, scan.addon, coord)
                if not ok then return false end
                if normalized(x) and normalized(y) and (x ~= 0 or y ~= 0) then
                    local key = map .. "/" .. coord
                    if not row.seen[key] then
                        row.seen[key] = true
                        row.points[#row.points+1] = {mapID=map, x=x, y=y}
                    end
                end
            end
        end
    end
    return true
end

local function addMob(scan, id)
    if not integer(id) or scan.ids[id] then return true end
    scan.ids[id] = true
    local addon, zone = scan.addon, scan.map
    local ok, ignore = pcall(addon.ShouldIgnoreMob, addon, id, zone)
    if not ok then return false end
    if not readable(ignore) or ignore then return true end
    if scan.zoneMode and scan.phase then
        local checked, phased = pcall(scan.phase, addon, id, zone)
        if not checked then return false end
        if not readable(phased) or phased ~= true then return true end
    end
    local named, raw = pcall(addon.NameForMob, addon, id)
    if not named then return false end
    local name = safeName(raw)
    if not name then return true end

    local row = scan.byName[name]
    if not row then
        row = {name=name, id=id, points={}, seen={}}
        scan.byName[name] = row
        scan.rows[#scan.rows+1] = row
    end
    row.id = math.min(row.id, id)
    if scan.remaining == 0 then return true end
    local found, data = pcall(addon.GetData, addon, id)
    if not found then return false end
    local locations, failed = field(data, "locations")
    if failed then return false end
    if type(locations) ~= "table" then return true end
    if zone and not addPoints(scan, row, data, zone, rawget(locations, zone)) then return false end
    if scan.zoneMode or getmetatable(locations) ~= nil then return true end
    -- Only a single focused mob may contribute additional maps.
    local map
    for i = 1, MAX_MAPS do
        local coords
        map, coords = next(locations, map)
        if not readable(map) or map == nil or scan.remaining == 0 then break end
        if integer(map) and map ~= zone and not addPoints(scan, row, data, map, coords) then return false end
    end
    return true
end

local function byName(a, b)
    return a.name < b.name
end

local function byLocation(a, b)
    if a.mapID ~= b.mapID then return a.mapID < b.mapID end
    if a.x ~= b.x then return a.x < b.x end
    return a.y < b.y
end

local function catalogue(s, map, zoneMode)
    local addon = s.addon
    local gate, failed = field(addon, "CoordGateMet")
    if failed or (gate ~= nil and type(gate) ~= "function") then return end
    local scan = {addon=addon, map=map, zoneMode=zoneMode, rows={}, ids={}, byName={},
        gate=gate, remaining=MAX_TOTAL}
    if zoneMode then
        scan.phase, failed = field(addon, "IsMobInPhase")
        if failed or (scan.phase ~= nil and type(scan.phase) ~= "function") then return end
        local ok, iter, state, control = pcall(addon.IterateRelevantMobs, addon, map, true)
        if not ok or not readable(iter) then return end
        if iter == nil then return {} end
        if type(iter) ~= "function" then return end
        for i = 1, MAX_MOBS do
            local step, id = pcall(iter, state, control)
            if not step then return end
            if readable(id) and id == nil then break end
            if not addMob(scan, id) then return end
            if readable(id) then control = id end
        end
    else
        local ok, overlay = pcall(addon.GetModule, addon, "Overlay", true)
        if not ok then return end
        if not readable(overlay) or type(overlay) ~= "table" then overlay = nil end
        observeFocus(s, overlay)
        local id, check = field(overlay, "focus_id"), field(overlay, "IsFocused")
        if integer(id) and type(check) == "function" then
            local checked, focused = pcall(check, overlay, id, false)
            if not checked then return end
            if readable(focused) and focused == true and not addMob(scan, id) then return end
        end
    end
    table.sort(scan.rows, byName)
    for _, row in ipairs(scan.rows) do
        row.seen = nil
        table.sort(row.points, byLocation)
    end
    return scan.rows
end

local function collect(s)
    local db = field(s.addon, "db")
    local best = field(C_Map, "GetBestMapForUnit")
    local zoneMode = s.ctx.ZoneMode() and type(best) == "function"
    local map
    if type(best) == "function" then
        local ok, id = pcall(best, "player")
        if not ok then return end
        if integer(id) then map = id end
    end
    local cache = s.cache
    s.cache = nil
    if not zoneMode then return catalogue(s, map, false), map end
    if not map then return {}, nil end
    local now = type(GetTime) == "function" and GetTime()
    if not readable(now) or type(now) ~= "number" or not (now >= 0 and now < math.huge) then now = nil end
    if cache and rawequal(db, cache.db) and cache.map == map
        and now and now >= cache.time and now < cache.time+10 then
        s.cache = cache
        return cache.rows, map
    end
    local rows = catalogue(s, map, true)
    if rows and now then s.cache = {db=db, map=map, time=now, rows=rows} end
    return rows, map
end

local function playerPosition(map)
    local get = field(C_Map, "GetPlayerMapPosition")
    if not map or type(get) ~= "function" then return end
    local ok, pos = pcall(get, map, "player")
    if not ok or not readable(pos) or type(pos) ~= "table" then return end
    local xy = field(pos, "GetXY")
    local x, y
    if type(xy) == "function" then
        ok, x, y = pcall(xy, pos)
        if not ok then return end
    else
        x, y = field(pos, "x"), field(pos, "y")
    end
    if normalized(x) and normalized(y) then return x, y end
end

-- Core ranks the final targets. Use map distance only to decide which
-- locations or names survive the limits, including on cache hits.
local function selectNearest(rows, map)
    local x, y = playerPosition(map)
    for _, row in ipairs(rows) do
        row.distance = math.huge
        for _, p in ipairs(row.points) do
            p.distance = math.huge
            if p.mapID == map then
                p.distance = x and ((p.x-x)^2 + (p.y-y)^2) or 0
                row.distance = math.min(row.distance, p.distance)
            end
        end
        if #row.points > 8 then
            table.sort(row.points, function(a, b)
                if a.distance ~= b.distance then return a.distance < b.distance end
                return byLocation(a, b)
            end)
        end
    end
    if #rows > 64 then
        table.sort(rows, function(a, b)
            if x and a.distance ~= b.distance then return a.distance < b.distance end
            return byName(a, b)
        end)
    end
end

local function candidates(rows, map)
    for _, row in ipairs(rows) do
        if #rows > 64 or #row.points > 8 then
            selectNearest(rows, map)
            break
        end
    end
    local result = {}
    for i = 1, math.min(64, #rows) do
        local row = rows[i]
        local points
        if #row.points > 0 then
            points = {}
            for j = 1, math.min(8, #row.points) do
                local point = row.points[j]
                points[j] = {mapID=point.mapID, x=point.x, y=point.y}
            end
            if #row.points > 8 then table.sort(points, byLocation) end
        end
        result[i] = {scope="rare", intent="rare", entityKind="mob", targetName=row.name,
            npcID=row.id, knownSpawns=points}
    end
    -- Motion alone should not revise a snapshot or force new map projections.
    if #rows > 64 then table.sort(result, function(a, b) return a.targetName < b.targetName end) end
    return result
end

-- Keep revision comparisons independent of the mutable tables we hand out.
local function signature(rows)
    local parts = {}
    for _, row in ipairs(rows) do
        parts[#parts+1] = row.targetName
        parts[#parts+1] = row.npcID
        if row.knownSpawns then
            for _, p in ipairs(row.knownSpawns) do
                parts[#parts+1] = string.format("%d/%.17g/%.17g", p.mapID, p.x, p.y)
            end
        end
    end
    return table.concat(parts, "|")
end

function Adapter.GetSnapshot(ctx, request)
    local s = active
    if not s or s.ctx ~= ctx or not current(s) then return {status="unavailable", revision=0} end
    local combat = type(InCombatLockdown) == "function" and InCombatLockdown()
    local addon
    if readable(combat) and not combat then addon = host() end
    local rows, map
    s.changed = nil
    if addon then
        if not rawequal(s.addon, addon) then attach(s, addon) end
        rows, map = collect(s)
    end
    local output = rows and candidates(rows, map)
    if not current(s) then return {status="unavailable", revision=0} end
    if s.changed or not readable(_G.SilverDragon) or not rawequal(addon, _G.SilverDragon) then
        output, addon = nil, nil
    end
    local status = output and "ready" or (addon and "error" or "unavailable")
    local key = output and signature(output)
    if not key then s.cache = nil end
    if not key or key ~= s.key then s.revision = s.revision + 1 end
    s.key = key
    local floor = field(request, "requestedRevision")
    if integer(floor) then s.revision = math.max(s.revision, floor) end
    if s.revision > MAX_ID then return {status="error", revision=MAX_ID} end
    return {status=status, revision=s.revision, candidates=output}
end
