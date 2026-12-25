"""SilverDragon v2026.44 protocol doubles, executed under Lua 5.1."""
from pathlib import Path

import pytest
from lupa.lua51 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def run():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute("""
        NS, secret = {}, {}
        function issecretvalue(value) return rawequal(value, secret) end
        UNKNOWN, UNKNOWNOBJECT = "Unknown", "Unknown object"
        live, zone, mapID, now, px = true, false, 20, 100, .2
        function GetTime() return now end
        function InCombatLockdown() return combat end
        C_Map = {
            GetBestMapForUnit=function(unit) assert(unit=="player"); return mapID end,
            GetPlayerMapPosition=function(map, unit)
                assert(unit=="player" and map==mapID)
                return {GetXY=function() return px, .5 end}
            end,
        }
        reasons, hooks, callbacks = {}, {}, {}
        ctx = {
            IsCurrent=function() return live end,
            ZoneMode=function() return zone end,
            Invalidate=function(reason) table.insert(reasons, reason) end,
        }
        overlay = {focus_id=2}
        function overlay:IsFocused(id, treasure)
            assert(treasure==false)
            return self.focus_id==id and not self.focus_treasure
        end
        function overlay:FocusPoint(id) self.focus_id=id end
        function hooksecurefunc(object, key, fn)
            assert(object==overlay and key=="FocusPoint")
            table.insert(hooks, fn)
        end
        names, ids = {"Far rare","Close rare","Ignored","Phased"}, {1,2,3,4}
        data = {
            {locations={[20]={80005000}}},
            {locations={[20]={21005000,30005000,0},[30]={15002000}}},
        }
        scans, lookups, decodes = 0, 0, 0
        host = {db={}}
        function host:GetModule(key, silent)
            assert(key=="Overlay" and silent==true)
            return overlay
        end
        function host:IterateRelevantMobs(map, suppressAny)
            assert(suppressAny==true and map==mapID)
            scans=scans+1
            return coroutine.wrap(function()
                for _, id in ipairs(ids) do coroutine.yield(id, true, false) end
            end)
        end
        function host:ShouldIgnoreMob(id, map)
            assert(map==mapID)
            return id==3
        end
        function host:IsMobInPhase(id, map)
            assert(zone and map==mapID)
            return id~=4
        end
        function host:NameForMob(id)
            lookups=lookups+1
            return names[id]
        end
        function host:GetData(id) return data[id] end
        function host:CoordGateMet(record, map, coord)
            assert(record.locations[map])
            return coord~=30005000
        end
        function host:GetXY(coord)
            decodes=decodes+1
            return math.floor(coord/10000)/10000,(coord%10000)/10000
        end
        function host.RegisterCallback(owner, event, fn)
            assert(owner~=host and type(fn)=="function")
            callbacks[event]={owner=owner,fn=fn}
        end
        function host.UnregisterCallback(owner, event)
            assert(callbacks[event].owner==owner)
            callbacks[event]=nil
        end
        SilverDragon=host
        function enable()
            assert(A.IsAvailable({host="SilverDragon"})==true)
            assert(A.OnEnable(ctx)==true)
        end
        function read(request)
            local s=A.GetSnapshot(ctx, request or {})
            assert(s.status=="ready" and type(s.revision)=="number")
            return s.candidates, s.revision
        end
    """)
    lua.execute((ROOT / "Adapter.lua").read_text(encoding="utf-8"),
                "NextSilverDragon", lua.globals().NS)
    lua.execute("A=assert(NS.Adapter)")
    return lua.execute


def test_late_load_and_partial_api(run):
    run("""
        SilverDragon=nil
        assert(A.IsAvailable(ctx)==false and A.OnEnable(ctx)==false)
        SilverDragon={db={}}
        assert(A.IsAvailable(ctx)==false)
        SilverDragon=host
        host.db=nil
        assert(A.IsAvailable(ctx)==false)
        host.db={}
        enable()
        assert(scans==0 and lookups==0)
        SilverDragon=nil
        local s=A.GetSnapshot(ctx,{})
        assert(s.status=="unavailable" and not s.candidates)
    """)


def test_focus_reads_fresh_and_excludes_treasure_and_ignored_mobs(run):
    run("""
        enable()
        local rows, rev=read()
        local c=rows[1]
        assert(#rows==1 and c.targetName=="Close rare" and c.npcID==2)
        assert(c.scope=="rare" and c.entityKind=="mob" and c.intent=="rare")
        assert(#c.knownSpawns==2 and c.knownSpawns[1].mapID==20 and c.knownSpawns[2].mapID==30)
        assert(c.knownSpawns[1].x==.21 and c.knownSpawns[1].y==.5)
        overlay.focus_treasure=true
        local empty,nextRev=read()
        assert(#empty==0 and nextRev>rev)
        overlay.focus_treasure=false
        overlay.focus_id=3
        assert(#read()==0)
        overlay.focus_id=4
        assert(read()[1].targetName=="Phased")
        overlay.focus_id=nil
        assert(#read()==0)
        overlay=nil
        assert(#read()==0 and scans==0)
    """)


def test_zone_cache_is_private_expires_and_is_scoped(run):
    run("""
        zone=true
        enable()
        local rows,rev=read()
        assert(#rows==2 and rows[1].targetName=="Close rare" and rows[2].targetName=="Far rare")
        assert(#rows[1].knownSpawns==1 and rows[1].knownSpawns[1].mapID==20)
        assert(lookups==2 and scans==1)
        rows[1].targetName="Edited"
        rows[1].knownSpawns[1].x=0
        now=109.99
        local again,r=read({reason="subzone"})
        assert(r==rev and scans==1 and lookups==2)
        assert(again[1].targetName=="Close rare" and again[1].knownSpawns[1].x==.21)
        names[2]="New"
        now=110
        local newer,r2=read({requestedRevision=42})
        assert(newer[2].targetName=="New" and r2>=42 and scans==2)
        mapID=21
        ids={}
        assert(#read()==0 and #read()==0 and scans==3)
        mapID=nil
        assert(#read()==0 and scans==3)
        mapID=21
        ids={1}
        assert(#read()==1 and scans==4)
        zone=false
        assert(read()[1].targetName=="New")
        zone=true
        assert(#read()==1 and scans==5)
        SilverDragon=setmetatable({db={}}, {__index=host})
        ids={}
        assert(#read()==0 and scans==6)
    """)


def test_names_point_gates_dedup_and_legacy_optional_methods(run):
    run("""
        host.IsMobInPhase=nil
        host.CoordGateMet=nil
        zone=true
        ids={2,1,5,6,7,8,9,10,11,12,13,14,15,16}
        names[2]=" |cffffaa00Éclair|r "
        names[1]="Éclair"
        names[5],names[6],names[7]=UNKNOWN,UNKNOWNOBJECT,"/cast"
        names[8],names[9],names[10]="[x]","x;y","x|r|T"
        names[11],names[12],names[13]="x\\ny",string.rep("x",181),"   "
        names[14],names[15],names[16]=secret,"Custom",42
        data[1].locations[20]={80005000,21005000,999999999,-1,secret}
        enable()
        local rows=read()
        assert(#rows==2 and rows[1].targetName=="Custom" and not rows[1].knownSpawns)
        assert(rows[2].targetName=="Éclair" and #rows[2].knownSpawns==3)
        for _,p in ipairs(rows[2].knownSpawns) do
            assert(p.mapID==20 and p.x>=0 and p.x<=1 and p.y>=0 and p.y<=1)
        end
    """)


def test_nearest_survives_both_limits_and_moves_within_cache(run):
    run("""
        zone=true
        ids={}
        for i=1,70 do
            ids[i]=100+i
            names[100+i]=string.format("Mob%02d", i)
            data[100+i]={locations={[20]={90005000}}}
        end
        local points={}
        for i=1,12 do points[i]=80005000+i*10000 end
        points[13]=20005000
        data[170].locations[20]=points
        enable()
        local rows=read()
        assert(#rows==64)
        local found=false
        for _,row in ipairs(rows) do
            if row.npcID==170 then
                assert(#row.knownSpawns==8)
                for _,point in ipairs(row.knownSpawns) do
                    if point.x==.2 then found=true end
                end
            end
        end
        assert(found)
        px=.9
        local moved=read()
        for _,row in ipairs(moved) do assert(row.npcID~=170) end
        assert(scans==1)
    """)


def test_bounded_iterator_and_locations(run):
    run("""
        zone=true
        local calls=0
        function host:IterateRelevantMobs()
            return function()
                calls=calls+1
                assert(calls<1024)
                return 1
            end
        end
        for i=1,1000 do data[1].locations[20][i]=10005000+i end
        enable()
        assert(#read()==1 and calls<=512 and lookups==1 and decodes<=256)
    """)


def test_focus_hook_events_cleanup_and_stale_callbacks(run):
    run("""
        enable()
        hooks[1](overlay,1)
        assert(#reasons==1)
        zone=true
        read()
        hooks[1](overlay,2)
        assert(#reasons==1)
        local old=callbacks.IgnoreChanged.fn
        old("IgnoreChanged",2,true)
        assert(#reasons==2 and scans==1)
        read()
        assert(scans==2)
        assert(callbacks.CustomChanged and callbacks.Ready and callbacks.OptionsChanged)
        live=false
        old("IgnoreChanged")
        assert(#reasons==2 and A.GetSnapshot(ctx,{}).status=="unavailable")
        A.OnDisable(ctx)
        assert(next(callbacks)==nil)
        live=true
        zone=false
        enable()
        old("IgnoreChanged")
        assert(#hooks==1 and #reasons==2)
        A.OnDisable()
        hooks[1](overlay,2)
        assert(#reasons==2)
    """)


@pytest.mark.parametrize("method", [
    "IterateRelevantMobs", "ShouldIgnoreMob", "IsMobInPhase",
    "NameForMob", "GetData", "CoordGateMet", "GetXY",
])
def test_failure_never_commits_partial_or_expired_results(run, method):
    run(f"""
        zone=true
        enable()
        local _,rev=read()
        now=111
        local good=host.{method}
        host.{method}=function() error("upstream failure") end
        local failed=A.GetSnapshot(ctx,{{}})
        assert(failed.status=="error" and not failed.candidates and failed.revision>rev)
        host.{method}=good
        names[1]="Recovered"
        local rows,nextRev=read()
        assert(nextRev>failed.revision and rows[2].targetName=="Recovered")
    """)


def test_secret_ids_names_phase_gate_and_positions(run):
    run("""
        enable()
        overlay.focus_id=secret
        assert(#read()==0)
        zone=true
        mapID=secret
        assert(#read()==0 and scans==0)
        mapID=20
        ids={secret,1,2,3,4,5,6}
        names[5],names[6]="No coords","Hidden"
        data[5]={locations={[20]={10000,20000}}}
        function host:ShouldIgnoreMob(id)
            assert(id~=secret)
            if id==2 then return secret end
            return id==3
        end
        function host:IsMobInPhase(id)
            if id==4 then return secret end
            return true
        end
        function host:CoordGateMet(record,map,coord)
            if coord==20000 then return secret end
            return true
        end
        function host:GetXY(coord)
            assert(coord~=20000)
            return secret,.2
        end
        names[6]=secret
        local rows=read()
        assert(#rows==2 and rows[2].targetName=="No coords")
        assert(not rows[1].knownSpawns and not rows[2].knownSpawns)
    """)


def test_combat_and_stale_generation_cannot_serve_cached_rows(run):
    run("""
        zone=true
        enable()
        read()
        combat=true
        assert(A.GetSnapshot(ctx,{}).status=="unavailable" and scans==1)
        combat=false
        ids={}
        assert(#read()==0 and scans==2)
        local old=ctx
        ctx={IsCurrent=old.IsCurrent, ZoneMode=old.ZoneMode, Invalidate=old.Invalidate}
        enable()
        A.OnDisable(old)
        assert(A.GetSnapshot(old,{}).status=="unavailable")
        assert(#read()==0)
        function host:NameForMob() live=false; return "Too late" end
        zone=false
        local s=A.GetSnapshot(ctx,{})
        assert(s.status=="unavailable" and not s.candidates)
    """)


def test_missing_map_api_falls_back_to_overlay_without_host_database_walk(run):
    run("""
        zone=true
        C_Map=nil
        mapID=nil
        host.RegisterCallback=nil
        host.UnregisterCallback=nil
        hooksecurefunc=nil
        enable()
        assert(read()[1].npcID==2 and scans==0)
        overlay.IsFocused=nil
        assert(#read()==0)
    """)


def test_catalogue_changed_during_read_is_never_cached(run):
    run("""
        zone=true
        enable()
        local original=host.NameForMob
        function host:NameForMob(id)
            callbacks.CustomChanged.fn("CustomChanged")
            return original(self,id)
        end
        local s=A.GetSnapshot(ctx,{})
        assert(not s.candidates and s.status~="ready")
        host.NameForMob=original
        ids={}
        assert(#read()==0 and scans==2)
    """)


def test_lost_host_or_database_drops_cached_targets(run):
    run("""
        zone=true
        enable()
        assert(#read()==2)
        host.db=nil
        assert(A.IsAvailable(ctx)==false)
        host.db={}
        ids={}
        assert(#read()==0)
        host.db={}
        ids={1}
        assert(#read()==1)
    """)


def test_failed_iterator_and_optional_filter_access_are_not_empty_success(run):
    run("""
        zone=true
        enable()
        local good=host.IterateRelevantMobs
        function host:IterateRelevantMobs()
            return coroutine.wrap(function() coroutine.yield(2); error("interrupted") end)
        end
        local failed=A.GetSnapshot(ctx,{})
        assert(failed.status=="error" and not failed.candidates)
        host.IterateRelevantMobs=good
        host.CoordGateMet=nil
        setmetatable(host,{__index=function(_,key)
            if key=="CoordGateMet" then error("unavailable") end
        end})
        failed=A.GetSnapshot(ctx,{})
        assert(failed.status=="error" and not failed.candidates)
        setmetatable(host,nil)
        assert(#read()==2)
    """)


def test_nil_targets_and_secret_player_location_have_safe_fallbacks(run):
    run("""
        zone=true
        enable()
        local good=host.IterateRelevantMobs
        function host:IterateRelevantMobs() return nil end
        assert(#read()==0)
        host.IterateRelevantMobs=good
        now=111
        ids={1}
        local coords={}
        for i=1,20 do coords[i]=10005000+i end
        data[1].locations[20]=coords
        px=secret
        local rows=read()
        assert(#rows==1 and #rows[1].knownSpawns==8)
        now=50
        ids={}
        assert(#read()==0)
    """)


def test_cached_points_keep_stable_revision_when_selection_is_unchanged(run):
    run("""
        zone=true
        ids={2}
        data[2].locations[20]={10005000,11005000,12005000,13005000,14005000,
                               15005000,16005000,17005000,90005000}
        enable()
        px=.1
        local first,r=read()
        px=.17
        local second,r2=read()
        assert(#second[1].knownSpawns==8 and r==r2 and scans==1)
        px=.9
        local third,r3=read()
        assert(r3>r2 and scans==1)
    """)


def test_overlay_loaded_late_and_replaced(run):
    run("""
        local first=overlay
        overlay=nil
        enable()
        assert(#read()==0 and #hooks==0)
        overlay=first
        assert(#read()==1 and #hooks==1)
        overlay=setmetatable({focus_id=1},{__index=first})
        assert(read()[1].npcID==1 and #hooks==2)
        hooks[1](first,2)
        assert(#reasons==0)
        hooks[2](overlay,1)
        assert(#reasons==1)
    """)
