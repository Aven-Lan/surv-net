import bpy, math, os
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLB = os.path.join(ROOT, "app", "static", "models", "camp_mat.glb")
BLEND = os.path.join(ROOT, "assets_src", "camp_mat.blend")
PREVIEW = os.path.join(ROOT, "docs", "mat-preview.png")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def srgb2lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def make_mat(name, rgb255, rough=0.85, metal=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    lin = tuple(srgb2lin(x) for x in rgb255)
    b.inputs["Base Color"].default_value = (*lin, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    m.diffuse_color = (*lin, 1.0)
    return m

M_TOP = make_mat("MatTop", (44, 124, 130), 0.9)
M_BASE = make_mat("MatBase", (37, 46, 42), 0.95)
M_RIDGE = make_mat("MatRidge", (60, 151, 156), 0.88)
M_STRIPE = make_mat("MatStripe", (219, 204, 169), 0.85)
M_TAG = make_mat("MatTag", (213, 112, 45), 0.7)

OBJS = []
def add_obj(obj, mat, name):
    obj.name = name; obj.data.materials.append(mat); OBJS.append(obj); return obj

def smooth(obj):
    for p in obj.data.polygons: p.use_smooth = True

def apply_scale(obj):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.select_set(False)

def box(name, dims, loc, mat, bevel_width=0.0, segments=3, smooth_shade=False):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = add_obj(bpy.context.object, mat, name)
    obj.scale = dims
    apply_scale(obj)
    if bevel_width:
        mod = obj.modifiers.new("Rounded", "BEVEL")
        mod.width = bevel_width; mod.segments = segments
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True); bpy.ops.object.modifier_apply(modifier=mod.name); obj.select_set(False)
    if smooth_shade: smooth(obj)
    return obj

# base slab (dark underside)
box("MatBase", (0.60, 1.80, 0.028), (0, 0, 0.014), M_BASE, bevel_width=0.035, segments=4, smooth_shade=True)
# top foam slab
box("MatTop", (0.585, 1.785, 0.040), (0, 0, 0.045), M_TOP, bevel_width=0.030, segments=4, smooth_shade=True)

# raised grip ribs across the width
for i, y in enumerate((-0.66, -0.33, 0.0, 0.33, 0.66)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.012, depth=0.54, location=(0, y, 0.066))
    rib = add_obj(bpy.context.object, M_RIDGE, "MatRib%d" % i)
    rib.rotation_euler[1] = math.radians(90)
    smooth(rib)

# head-side stripe
box("MatStripe", (0.565, 0.085, 0.004), (0, 0.72, 0.0665), M_STRIPE, bevel_width=0.008, segments=2)
# small orange corner tag
box("MatTag", (0.095, 0.040, 0.003), (0.20, -0.83, 0.0665), M_TAG, bevel_width=0.006, segments=2)

bpy.ops.wm.save_as_mainfile(filepath=BLEND)

# preview scene
ground_mat = make_mat("PreviewGround", (58, 76, 48), 0.98)
bpy.ops.mesh.primitive_plane_add(size=5, location=(0, 0, -0.005))
ground = bpy.context.object; ground.name = "PreviewGround"; ground.data.materials.append(ground_mat)

cam_data = bpy.data.cameras.new("PreviewCam"); cam = bpy.data.objects.new("PreviewCam", cam_data)
scene.collection.objects.link(cam)
cam.location = (1.45, -2.10, 1.45)
target = Vector((0.0, 0.0, 0.02))
cam.rotation_mode = 'QUATERNION'; cam.rotation_quaternion = (target - cam.location).to_track_quat('-Z', 'Y')
cam_data.lens = 58
scene.camera = cam

sun_data = bpy.data.lights.new("PreviewSun", 'SUN'); sun_data.energy = 3.0; sun_data.angle = math.radians(8)
sun = bpy.data.objects.new("PreviewSun", sun_data); scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(55), math.radians(15), math.radians(-30))
area_data = bpy.data.lights.new("PreviewFill", 'AREA'); area_data.energy = 180; area_data.size = 3.0
area = bpy.data.objects.new("PreviewFill", area_data); scene.collection.objects.link(area)
area.location = (-2.0, 1.5, 3.0); area.rotation_euler = (math.radians(45), 0, math.radians(-45))

world = bpy.data.worlds.new("PreviewWorld"); scene.world = world; world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.055, 0.07, 0.09, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.75

scene.render.engine = 'BLENDER_EEVEE'
try: scene.eevee.taa_render_samples = 48
except Exception: pass
scene.render.resolution_x = 1100; scene.render.resolution_y = 800; scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'; scene.render.filepath = PREVIEW
scene.view_settings.view_transform = 'AgX'
try: scene.view_settings.look = 'AgX - Medium High Contrast'
except Exception: pass
bpy.ops.render.render(write_still=True)

bpy.ops.object.select_all(action='DESELECT')
for o in OBJS: o.select_set(True)
bpy.context.view_layer.objects.active = OBJS[0]
bpy.ops.export_scene.gltf(filepath=GLB, export_format='GLB', use_selection=True,
                          export_apply=True, export_cameras=False, export_lights=False,
                          export_yup=True, export_texcoords=True, export_normals=True,
                          export_materials='EXPORT')
print("MAT_OBJECTS", len(OBJS)); print("GLB", GLB); print("PREVIEW", PREVIEW)
