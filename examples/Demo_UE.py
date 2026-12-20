"""Run once in a disposable, unsaved UE 5.8.4 level. This generates transient actors."""

import random
import unreal as u

V, R = u.Vector, u.Rotator
ed = u.get_editor_subsystem(u.UnrealEditorSubsystem)
world = ed.get_editor_world()
le = u.get_editor_subsystem(u.LevelEditorSubsystem)
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
if ed.get_game_world() or not world or not world.get_path_name().startswith("/Temp/"):
    raise RuntimeError("Create a temporary level with File > New Level, outside Play mode.")
if any(
    a.get_actor_label() in ("Car_01", "Car_02", "Car_03")
    for a in u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
):
    raise RuntimeError("A demo label already exists. Use a fresh level.")


def command(s):
    u.SystemLibrary.execute_console_command(world, s)


for key in [le.get_active_viewport_config_key()]:
    le.editor_set_game_view(True, key)
    le.set_level_viewport_camera_info(V(-800, -1000, 10850), R(roll=0, pitch=-30, yaw=52), key)
    le.set_level_viewport_fov(55, key)
base = u.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
shapes = {n: u.load_asset("/Engine/BasicShapes/" + n) for n in ("Cube", "Cylinder", "Sphere")}
mats = {}


def color(key, c):
    if key in mats:
        return mats[key]
    rgb = [(int(key[i : i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)]
    mi = c.create_dynamic_material_instance(0, base)
    mi.set_vector_parameter_value("Color", u.LinearColor(*rgb, 1))
    mats[key] = mi
    return mi


def shape(pos, size, col, kind="Cube", rot=(0, 0, 0), car=None, label=None):
    x, y, z = pos
    a = actors.spawn_actor_from_class(u.StaticMeshActor, V(x, y, z + 10000), R(*rot), transient=True)
    c = a.static_mesh_component
    c.set_mobility(u.ComponentMobility.MOVABLE)
    c.set_static_mesh(shapes[kind])
    a.set_actor_enable_collision(False)
    a.set_actor_scale3d(V(*[i / 100 for i in size]))
    c.set_material(0, color(col, c))
    if label:
        a.set_actor_label(label)
    if car:
        keep = u.AttachmentRule.KEEP_WORLD
        a.attach_to_actor(car, "", keep, keep, keep, False)
        a.set_actor_relative_location(V(x, y, z), False, True)
    return a


def car(i, paint, dark):
    root = shape((0, 0, 0), (100, 100, 100), "191e32", label="Car_%02d" % i)
    root.static_mesh_component.set_static_mesh(None)

    def carpart(x, y, z, a, b, c, col, kind="Cube", rot=(0, 0, 0)):
        return shape((x, y, z), (a, b, c), col, kind, rot, root)

    carpart(0, 0, 43, 351, 153, 40, dark)
    carpart(-6, 0, 65, 367, 155, 37, paint)
    carpart(103, 0, 81, 154, 148, 11, paint)
    carpart(-29, 0, 93, 183, 138, 42, "162541")
    carpart(-37, 0, 120, 133, 133, 12, paint)
    carpart(51, 0, 99, 44, 134, 9, "32587a", rot=(0, -40, 0))
    carpart(-114, 0, 99, 52, 132, 9, "274966", rot=(0, 37, 0))
    carpart(-170, 0, 98, 16, 169, 7, dark)
    carpart(178, 0, 49, 19, 156, 17, "192034")
    carpart(185, 0, 39, 17, 169, 6, paint)
    for y in (-1, 1):
        carpart(179, y * 51, 71, 10, 41, 12, "fff5c3")
        carpart(-190, y * 50, 67, 8, 51, 14, "ff265c")
        carpart(-1, y * 70, 99, 9, 4, 36, paint)
        carpart(0, y * 80, 49, 140, 7, 6, "fff2d6")
        carpart(-169, y * 53, 88, 7, 7, 18, dark)
        carpart(45, y * 84, 93, 18, 20, 8, paint)
        for x in (-114, 110):
            for radius, thick, offset, shade in [
                (70, 26, 77, "101629"),
                (49, 5, 91, "587190"),
                (36, 6, 94, "202c45"),
                (15, 8, 96, paint),
            ]:
                carpart(x, y * offset, 35, radius, radius, thick, shade, "Cylinder", (90, 0, 0))
    for x, z, w in [(112, 88, 129), (-37, 127, 130), (-156, 85, 42)]:
        for j in [-1, 1]:
            carpart(x, j * 12, z, w, 15, 2, "ffefca")
    root.set_actor_location(V(0, (i - 2) * 250, 10000), False, True)
    return root


cars = [car(1, "f15342", "933138"), car(2, "12d0cb", "116181"), car(3, "ffb32c", "ae4613")]
shape((0, 0, -61), (22000, 22000, 90), "222f4b")
shape((0, 0, -10), (9500, 1030, 20), "364762")
for j in (-1, 1):
    shape((0, j * 435, 1), (9500, 10, 2), "d5e6e8")
    shape((0, j * 480, 15), (9500, 46, 35), "192c4d")
    shape((0, j * 482, 33), (9500, 15, 4), "42ced8")
    for x in range(-3000, 3100, 216):
        shape((x, j * 125, 1), (96, 6, 2), "e4eadf")
        shape((x, j * 458, 23), (90, 7, 17), "f3af31")
    for x in range(-2400, 2401, 600):
        shape((x, j * 570, 151), (17, 17, 330), "162135")
        shape((x, j * 555, 300), (36, 56, 23), "f9e7a8")
rng = random.Random(5)
for j in [-1, 1]:
    for x in range(-3000, 3001, 365):
        h = rng.randrange(180, 870)
        y = j * rng.randrange(975, 1390)
        shape((x, y, h / 2), (315, 395, h), rng.choice(["27355a", "465977", "254665", "3b4065"]))
        for k in range(4):
            shape(
                (x - 85 + 60 * k, y - j * 201, h * 0.68),
                (23, 10, h * 0.45),
                rng.choice(["364670", "587fb2", "ffad4f", "23b8cf"]),
            )
actors.set_selected_level_actors([])
command("viewmode unlit")
le.editor_invalidate_viewports()
