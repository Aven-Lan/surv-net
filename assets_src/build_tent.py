import bpy, bmesh, math, os
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLB = os.path.join(ROOT, "app", "static", "models", "tent.glb")
BLEND = os.path.join(ROOT, "assets_src", "tent.blend")
PREVIEW = os.path.join(ROOT, "docs", "tent-preview.png")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def srgb2lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def make_mat(name, rgb255, rough=0.9, metal=0.0, emit255=None, emit_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    lin = tuple(srgb2lin(x) for x in rgb255)
    b.inputs["Base Color"].default_value = (*lin, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit255:
        e = tuple(srgb2lin(x) for x in emit255)
        b.inputs["Emission Color"].default_value = (*e, 1.0)
        b.inputs["Emission Strength"].default_value = emit_strength
    m.diffuse_color = (*lin, 1.0)
    return m

M_CANVAS = make_mat("TentCanvas", (190, 119, 62), 0.92)
M_CANVAS_DARK = make_mat("TentCanvasDark", (135, 78, 43), 0.94)
M_DOOR = make_mat("TentDoor", (44, 31, 22), 0.95)
M_TRIM = make_mat("TentTrim", (218, 197, 153), 0.78)
M_POLE = make_mat("TentPole", (38, 36, 33), 0.38, 0.55)
M_ROPE = make_mat("TentRope", (183, 167, 137), 0.9)
M_PEG = make_mat("TentPeg", (67, 61, 53), 0.55, 0.35)
M_LANT_METAL = make_mat("LanternMetal", (36, 34, 30), 0.35, 0.6)
M_LANT_GLASS = make_mat("LanternGlow", (255, 178, 92), 0.28, 0.0, (255, 150, 62), 7.5)
M_TARP = make_mat("TentGroundsheet", (53, 63, 48), 0.98)

MODEL_OBJS = []

def link_obj(obj, material=None, model=True):
    if material:
        obj.data.materials.append(material)
    scene.collection.objects.link(obj)
    if model:
        MODEL_OBJS.append(obj)
    return obj

def mesh_obj(name, verts, faces, mats, face_mats, thickness=None, bevel=0.0):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.validate(); me.update()
    for m in mats:
        me.materials.append(m)
    for p, idx in zip(me.polygons, face_mats):
        p.material_index = idx
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    obj = bpy.data.objects.new(name, me)
    link_obj(obj)
    if thickness:
        mod = obj.modifiers.new("FabricThickness", "SOLIDIFY")
        mod.thickness = thickness
        mod.offset = 0.0
        mod.use_rim = True
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.modifier_apply(modifier=mod.name)
        obj.select_set(False)
    if bevel:
        mod = obj.modifiers.new("SoftEdges", "BEVEL")
        mod.width = bevel; mod.segments = 1
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.modifier_apply(modifier=mod.name)
        obj.select_set(False)
    return obj

def cyl_between(p1, p2, r, mat, name, verts=10, smooth=True):
    p1 = Vector(p1); p2 = Vector(p2)
    d = p2 - p1
    length = d.length
    if length < 1e-6:
        return None
    mid = (p1 + p2) / 2
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=length, location=mid)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_mode = 'QUATERNION'
    obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d.normalized())
    obj.data.materials.append(mat)
    if smooth:
        for p in obj.data.polygons:
            p.use_smooth = True
    MODEL_OBJS.append(obj)
    return obj

def add_primitive(op, name, mat, **kw):
    op(**kw)
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    MODEL_OBJS.append(obj)
    return obj

W, L, H = 2.2, 2.8, 1.35
# Main A-frame shell: front/back gables + two slopes + floor
verts = [
    (-W/2, -L/2, 0), (W/2, -L/2, 0), (0, -L/2, H),   # front gable
    (-W/2,  L/2, 0), (W/2,  L/2, 0), (0,  L/2, H),   # back gable
]
faces = [(0,1,2), (4,3,5), (0,3,5,2), (1,4,5,2), (0,1,4,3)]
body = mesh_obj("TentShell", verts, faces, [M_CANVAS, M_CANVAS_DARK],
                [1, 1, 0, 0, 1], thickness=0.028, bevel=0.018)

# Dark door panel on the front
door_y = -L/2 - 0.016
dv = [(-0.45, door_y, 0.04), (0.45, door_y, 0.04), (0.0, door_y, H - 0.18)]
door = mesh_obj("TentDoor", dv, [(0,1,2)], [M_DOOR], [0], thickness=0.008)
cyl_between((0.0, door_y - 0.006, 0.07), (0.0, door_y - 0.006, H - 0.21), 0.006, M_TRIM, "TentZipper", 8)

# Poles
cyl_between((0, -L/2 - 0.16, H + 0.025), (0, L/2 + 0.16, H + 0.025), 0.022, M_POLE, "RidgePole", 10)
for yy, tag in ((-L/2 - 0.03, "Front"), (L/2 + 0.03, "Back")):
    cyl_between((-W/2, yy, 0.02), (0, yy, H + 0.02), 0.018, M_POLE, tag + "PoleL", 8)
    cyl_between((W/2, yy, 0.02), (0, yy, H + 0.02), 0.018, M_POLE, tag + "PoleR", 8)
# foot poles along ground edges
cyl_between((-W/2, -L/2 - 0.02, 0.035), (W/2, -L/2 - 0.02, 0.035), 0.013, M_POLE, "FrontGroundPole", 8)
cyl_between((-W/2, L/2 + 0.02, 0.035), (W/2, L/2 + 0.02, 0.035), 0.013, M_POLE, "BackGroundPole", 8)

# Guy lines and pegs
peg_positions = []
for sx in (-1, 1):
    canvas_pt = (sx * (W/2 - 0.75 * (W/2) / H), 0, 0.75)
    peg = (sx * (W/2 + 0.78), 0, 0.02)
    cyl_between(canvas_pt, peg, 0.006, M_ROPE, "GuyLineSide", 6)
    peg_positions.append(peg)
for i, p in enumerate(peg_positions):
    peg = add_primitive(bpy.ops.mesh.primitive_cylinder_add, "TentPeg%d" % i, M_PEG,
                        vertices=7, radius=0.022, depth=0.24, location=(p[0], p[1], 0.11))
    peg.rotation_euler[0] = math.radians(12 if p[1] < 0 else -12)

# Groundsheet
matvert = [(-W/2 - 0.10, -L/2 - 0.10, 0.006), (W/2 + 0.10, -L/2 - 0.10, 0.006),
           (W/2 + 0.10, L/2 + 0.10, 0.006), (-W/2 - 0.10, L/2 + 0.10, 0.006)]
mesh_obj("TentGroundsheet", matvert, [(0,1,2,3)], [M_TARP], [0])

# Lantern outside the entrance
lx, ly = 0.84, -L/2 - 0.58
add_primitive(bpy.ops.mesh.primitive_cylinder_add, "LanternBase", M_LANT_METAL,
              vertices=12, radius=0.075, depth=0.045, location=(lx, ly, 0.025))
add_primitive(bpy.ops.mesh.primitive_uv_sphere_add, "LanternGlass", M_LANT_GLASS,
              segments=12, ring_count=8, radius=0.066, location=(lx, ly, 0.125))
add_primitive(bpy.ops.mesh.primitive_cylinder_add, "LanternTop", M_LANT_METAL,
              vertices=12, radius=0.060, depth=0.040, location=(lx, ly, 0.205))
# handle
h = add_primitive(bpy.ops.mesh.primitive_torus_add, "LanternHandle", M_LANT_METAL,
                  major_radius=0.065, minor_radius=0.007, major_segments=16, minor_segments=6,
                  location=(lx, ly, 0.265))
h.rotation_euler[0] = math.radians(90)

# Save source .blend
bpy.ops.wm.save_as_mainfile(filepath=BLEND)

# Preview scene: ground, camera, lights (not exported)
ground_mat = make_mat("PreviewGround", (58, 76, 48), 0.98)
bpy.ops.mesh.primitive_plane_add(size=24, location=(0, 0, -0.012))
ground = bpy.context.object; ground.name = "PreviewGround"; ground.data.materials.append(ground_mat)

# camera
cam_data = bpy.data.cameras.new("PreviewCam")
cam = bpy.data.objects.new("PreviewCam", cam_data)
scene.collection.objects.link(cam)
cam.location = (-4.6, -6.4, 3.1)
target = Vector((0.0, 0.0, 0.63))
cam.rotation_mode = 'QUATERNION'
cam.rotation_quaternion = (target - cam.location).to_track_quat('-Z', 'Y')
cam_data.lens = 52
scene.camera = cam

# lights
sun_data = bpy.data.lights.new("PreviewSun", 'SUN')
sun_data.energy = 3.2
sun_data.angle = math.radians(8)
sun = bpy.data.objects.new("PreviewSun", sun_data); scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(52), math.radians(18), math.radians(-35))
point_data = bpy.data.lights.new("PreviewWarm", 'POINT')
point_data.energy = 120; point_data.color = (1.0, 0.62, 0.32); point_data.shadow_soft_size = 0.18
point = bpy.data.objects.new("PreviewWarm", point_data); scene.collection.objects.link(point)
point.location = (lx, ly, 0.32)
area_data = bpy.data.lights.new("PreviewFill", 'AREA')
area_data.energy = 260; area_data.size = 4.0; area_data.color = (0.55, 0.66, 0.92)
area = bpy.data.objects.new("PreviewFill", area_data); scene.collection.objects.link(area)
area.location = (-4.5, 1.5, 5.0); area.rotation_euler = (math.radians(48), 0, math.radians(-60))

world = bpy.data.worlds.new("PreviewWorld")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.08, 0.11, 0.16, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.8

# render settings
scene.render.engine = 'BLENDER_EEVEE'
try:
    scene.eevee.taa_render_samples = 48
except Exception:
    pass
scene.render.resolution_x = 1100
scene.render.resolution_y = 820
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.filepath = PREVIEW
scene.view_settings.view_transform = 'AgX'
try:
    scene.view_settings.look = 'AgX - Medium High Contrast'
except Exception:
    pass
bpy.ops.render.render(write_still=True)

# Export only model objects
bpy.ops.object.select_all(action='DESELECT')
for o in MODEL_OBJS:
    o.select_set(True)
bpy.context.view_layer.objects.active = MODEL_OBJS[0]
bpy.ops.export_scene.gltf(
    filepath=GLB, export_format='GLB', use_selection=True,
    export_apply=True, export_cameras=False, export_lights=False,
    export_yup=True, export_texcoords=True, export_normals=True,
    export_materials='EXPORT'
)
print("MODEL_OBJECTS", len(MODEL_OBJS))
print("GLB", GLB)
print("PREVIEW", PREVIEW)
