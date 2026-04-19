# append near the end of workers/simulator.py after building df rows,
# add lightweight fields before writing parquet.

# Example (inside your creation of station_events, cycle_time):
# ev_rows[i]["zone"] = names.zone_of_station(ev_rows[i]["station_id"])
# cy_rows[i]["zone"] = names.zone_of_station(cy_rows[i]["station_id"])
# Also stamp a simple shift/team for flavor:
# ev_rows[i]["shift"] = "A"
# cy_rows[i]["shift"] = "A"
# Optional team:
# ev_rows[i]["team"] = "Team-1"
# cy_rows[i]["team"] = "Team-1"
