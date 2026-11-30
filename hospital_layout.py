"""
Where the patient routes run on the hospital-layout background image.

Shared by ``resources/make_hospital_background.py`` (which paints them onto the
floor) and ``system_preview.py`` (which draws them over a copy of the image
without painted arrows, each as thick as the share of patients taking it).
Coordinates are pixels in the 3600 x 1425 image.
"""

IMG_W, IMG_H = 3600, 1425

# Plot units the animation (and the preview) use for the same image
PLOT_W, PLOT_H = 700, 675


def px_to_plot(x, y):
    """Image pixels to plot units (the inverse of ux/uy in the image script)."""
    return x / IMG_W * PLOT_W, (1 - y / IMG_H) * PLOT_H


# Which patients take each route. The share of all arrivals on a route is
# worked out from the patient mix sliders in system_preview.flow_shares().
#   all         everyone, before the trauma / non-trauma split at triage
#   trauma      trauma patients
#   non_trauma  non-trauma patients, up to the split after examination
#   nt_treated  non-trauma patients who need treatment
#   nt_home     non-trauma patients who go home after examination
#
# Each route is (flow, colour, points). The last point is the arrow tip.
FLOW_PATHS = [
    # Entrance to the triage waiting room (in at the top, where there's room
    # for a thick arrowhead), then into the triage rooms
    ("all", "green", [(203, 205), (312, 205), (312, 289)]),
    ("all", "green", [(582, 668), (582, 742)]),
    # Trauma (red) and non-trauma (blue) leave triage side by side. They turn
    # close to the triage wall, to leave room for an arrowhead before the
    # waiting areas; the wall gaps in make_hospital_background.py match.
    ("trauma", "red", [(831, 775), (902, 775), (902, 208), (966, 208)]),
    ("non_trauma", "blue", [(831, 802), (922, 802), (922, 1060), (976, 1060)]),
    # Trauma: stabilisation, then treatment, then out
    ("trauma", "red", [(1261, 317), (1261, 382)]),
    ("trauma", "red", [(1560, 420), (2290, 420), (2290, 205), (2616, 205)]),
    ("trauma", "red", [(2936, 312), (2936, 382)]),
    ("trauma", "red", [(3280, 420), (3291, 420), (3291, 604)]),
    # Non-trauma: registration, then examination
    ("non_trauma", "blue", [(1271, 1162), (1271, 1237)]),
    ("non_trauma", "blue", [(1570, 1275), (1700, 1275), (1700, 1060), (1846, 1060)]),
    ("non_trauma", "blue", [(2126, 1162), (2126, 1237)]),
    # Out of examination to the split (no arrow tip: the route carries on)
    ("non_trauma", "blue", [(2410, 1275), (2590, 1275), (2590, 1060)]),
    # Those needing treatment carry on to the treatment waiting area...
    ("nt_treated", "blue", [(2590, 1060), (2676, 1060)]),
    ("nt_treated", "blue", [(2971, 1162), (2971, 1237)]),
    ("nt_treated", "blue", [(3270, 1275), (3292, 1275), (3292, 798)]),
    # ...and the rest go straight home
    ("nt_home", "blue", [(2590, 1046), (2590, 700), (3279, 700)]),
]

# Routes that join another rather than ending in an arrow tip
NO_ARROW_TIP = {(2410, 1275)}
