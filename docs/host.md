# SilverDragon rare targets

Connect grants the active context and reads the zone preference. Core owns shared targeting, deduplication between providers, world-distance ranking, buttons and macros. This adapter only reads SilverDragon.

**Client preview** · WoW Forever, Classic Era, TBC Anniversary, Mists Classic, Retail. The [manifest](../tools/product.json) pins the tested interface numbers. Verify the host in game before release.

[SilverDragon.toc](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/SilverDragon.toc) lists all five interfaces. Check focus changes and shared candidates with RareScanner.

## Host contract

Reviewed [SilverDragon v2026.44](https://github.com/kemayo/wow-silverdragon/tree/e0f0b3eb0ecbf28f327ca6d5e2fcbc29fba39f20) by Kemayo. Its [TOC](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/SilverDragon.toc#L1-L14) lists 16001. [CurseForge project 14647](https://www.curseforge.com/wow/addons/silver-dragon/license) lists All Rights Reserved. No SilverDragon code, data or libraries are bundled. The [legacy Next! behavior](https://github.com/simonjacknine/next/blob/ca9da401a05389c162f076cb2873162cc9d8e4a4/QuestTargets/RareScanner.lua#L330-L413) was reviewed under [GPL v3](https://github.com/simonjacknine/next/blob/ca9da401a05389c162f076cb2873162cc9d8e4a4/LICENSE). This repository has its own [license](../LICENSE).

| Operation | Source and behavior |
| --- | --- |
| Availability | [Core initialization](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/core.lua#L1-L16) exposes `SilverDragon`. Require its initialized `db` and lookup methods. The Overlay module can load later. |
| Focus | Read [Overlay](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/Overlay/module.lua#L219-L255) on each request. Require a positive `focus_id` and `IsFocused(id, false)` to exclude treasures. Include locations on other maps. |
| Zone | [IterateRelevantMobs(mapID, true)](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/core.lua#L660-L695) reads the current map index and map-specific custom mobs, excluding wildcard subscriptions. Read only `locations[mapID]`. A missing player map yields an empty snapshot. An absent map API falls back to focus. |
| Filters | Apply [ShouldIgnoreMob](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/core.lua#L829-L843) in both modes. Apply [IsMobInPhase and CoordGateMet](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/core.lua#L716-L745) when present. Phase applies only in zone mode. A blocked point removes that hint, leaving the name eligible. |
| Names and locations | Read [NameForMob and GetXY](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/util.lua#L149-L213) and [GetData](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/core.lua#L142-L149). Strip color escapes and surrounding whitespace. Skip secret, unknown, unsafe or oversized names. Identical cleaned names share locations and the lowest NPC ID. Only normalized points with a valid map and a position other than `(0,0)` cross the boundary. |

## Refresh and limits

A valid zone result, including an empty one, lasts up to ten seconds on the same host, database and map. Switching to focus clears it. [Ready](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/core.lua#L503-L533), [IgnoreChanged and CustomChanged](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/core.lua#L631-L657) and [OptionsChanged](https://github.com/kemayo/wow-silverdragon/blob/v2026.44/Overlay/module.lua#L175-L194) clear the cache and request a refresh. A secure post-hook on `FocusPoint` requests a focus refresh. Callbacks do no scanning. Disable unregisters the catalogue callbacks and makes the permanent post-hook inert. There is no timer, subzone listener or database sweep. Changes without a host notification become visible on the first read after expiry.

A read visits at most 256 iterator entries, 128 coordinate slots per mob and map, and 2,048 coordinate slots in total. Focus checks the current map first and walks up to 32 map keys on that mob. The snapshot holds at most 64 targets with eight points each. When trimming, the adapter uses squared distance in normalized player-map coordinates if available. This is approximate and can only rank points inside the read limits. Without a player position, names sort alphabetically and current-map locations take priority during trimming. Stable output order avoids new revisions when movement leaves the selected set unchanged. A failed host call during collection drops the partial batch. An empty selection returns `ready` with an empty list.

## Verification

Run `python -m pytest -q tests` with Lupa and Lua 5.1. The adapter tests use host doubles. WoWHated's local Forever UI export was 1.60.1.71346. The matching [71619 client source](https://github.com/Gethe/wow-ui-source/tree/2b3f09328bec9bc7ccc08aa3a15090d0307d86ac/Interface/AddOns) confirms the [map calls](https://github.com/Gethe/wow-ui-source/blob/2b3f09328bec9bc7ccc08aa3a15090d0307d86ac/Interface/AddOns/Blizzard_APIDocumentationGenerated/MapDocumentation.lua#L437-L453) and [vector access](https://github.com/Gethe/wow-ui-source/blob/2b3f09328bec9bc7ccc08aa3a15090d0307d86ac/Interface/AddOns/Blizzard_SharedXML/Vector2D.lua#L77-L79). The Forever lint index lacks a complete list of globals.

In game, change focus between a rare and a treasure, toggle ignore and zone search, cross a map boundary and return during combat. Verify the first eligible click, phase-dependent points and the shared action with both rare providers enabled. Live event timing, protected-action behavior and taint require the client.
