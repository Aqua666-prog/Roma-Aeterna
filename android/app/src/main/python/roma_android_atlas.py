"""Use original atlas geometry, projected paths and map-mode colors.

No contemporary borders, no remote tiles. Called only on the engine worker.
"""
def build_map(game, player):
    atlas = game._atlas_atlas()
    world = game._atlas_runtime_world(player)
    modes = game.ROMA_ATLAS.MODES
    project = atlas.projection(width=1600)
    regions = []
    for province in atlas:
        name = province.name
        state = world[name] if name in world else None
        if state is None:
            continue
        x, y = project(*province.label_lonlat)
        regions.append({
            "name": name, "path": province.svg_path(project),
            "x": x, "y": y,
            "colors": {key: mode.fill(state) for key, mode in modes.items()},
            "captured": state.captured, "population": state.population,
            "wealth": state.wealth, "unrest": state.unrest,
            "religion": state.religion, "capital": state.capital,
            "cities": [{"name": str(city.get("name", "")),
                        "captured": bool(city.get("captured")),
                        "type": str(city.get("type", ""))}
                       for city in state.cities],
        })
    return {
        "width": 1600, "height": round(project.height),
        "regions": regions,
        "modes": [{"key": key, "title": mode.title, "legend": mode.legend}
                  for key, mode in modes.items()],
    }
