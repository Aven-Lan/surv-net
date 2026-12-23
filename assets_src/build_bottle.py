import bpy, bmesh, math, os
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLB = os.path.join(ROOT, "app", "static", "models", "water_bottle.glb")
BLEND = os.path.join(ROOT, "assets_src", "water_bottle.blend")
PREVIEW = os.path.join(ROOT, "docs", "bottle-preview.png")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def srgb2lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def make_mat(name, rgb255, rough=0.6, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    lin = tuple(srgb2lin(x) for x in rgb255)
    b.inputs["Base Color"].default_value = (*lin, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    m.diffuse_color = (*lin, 1.0)
    return m

M_STEEL = make_mat("BottleSteel", (190, 194, 198), 0.28, 0.9)
M_SLEEVE = make_mat("BottleSleeve", (26, 105, 112), 0.88)
M_LABEL = make_mat("BottleLabel", (231, 220, 194), 0.8)
M_CAP = make_mat("BottleCap", (38, 36, 33), 0.55)
M_ACCENT = make_mat("BottleAccent", (211, 112, 45), 0.55)

OBJS = []

def add_obj(obj, mat):
    obj.data.materials.append(mat)
    OBJS.append(obj)
    return obj

def smooth(obj):
    for p in obj.data.polygons:
        p.use_smooth = True

def bevel(obj, width=0.003, segments=2):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width; mod.segments = segments
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.select_set(False)

# Main bottle body
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.045, depth=0.16, location=(0, 0, 0.09))
body = add_obj(bpy.context.object, M_STEEL); body.name = "BottleBody"; bevel(body, 0.006, 3); smooth(body)

# Lower silicone sleeve
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.047, depth=0.12, location=(0, 0, 0.08))
sleeve = add_obj(bpy.context.object, M_SLEEVE); sleeve.name = "BottleSleeve"; bevel(sleeve, 0.003, 2); smooth(sleeve)

# Label band
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.0478, depth=0.036, location=(0, 0, 0.105))
label = add_obj(bpy.context.object, M_LABEL); label.name = "BottleLabel"; bevel(label, 0.0015, 1); smooth(label)
# Label triangle mark on the front (Blender -Y)
tri_v = [(-0.012, -0.0492, 0.098), (0.012, -0.0492, 0.098), (0.0, -0.0492, 0.115)]
tri_me = bpy.data.meshes.new("BottleMark")
tri_me.from_pydata(tri_v, [], [(0, 1, 2)]); tri_me.validate(); tri_me.update()
tri_obj = bpy.data.objects.new("BottleMark", tri_me); scene.collection.objects.link(tri_obj)
add_obj(tri_obj, M_ACCENT)
bm = bmesh.new(); bm.from_mesh(tri_me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(tri_me); bm.free()

# Shoulder
bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=0.0445, radius2=0.024, depth=0.045, location=(0, 0, 0.1925))
shoulder = add_obj(bpy.context.object, M_STEEL); shoulder.name = "BottleShoulder"; bevel(shoulder, 0.002, 2); smooth(shoulder)

# Neck
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.024, depth=0.022, location=(0, 0, 0.226))
neck = add_obj(bpy.context.object, M_STEEL); neck.name = "BottleNeck"; smooth(neck)

# Cap base ring
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.031, depth=0.007, location=(0, 0, 0.239))
ring = add_obj(bpy.context.object, M_ACCENT); ring.name = "BottleAccentRing"; smooth(ring)

# Cap
bpy.ops.mesh.primitive_cylinder_add(vertices=18, radius=0.030, depth=0.038, location=(0, 0, 0.258))
cap = add_obj(bpy.context.object, M_CAP); cap.name = "BottleCap"; bevel(cap, 0.003, 2); smooth(cap)

# Carry loop
bpy.ops.mesh.primitive_torus_add(major_radius=0.027, minor_radius=0.0038, major_segments=20, minor_segments=8,
                                 location=(0.036, 0, 0.252))
loop = add_obj(bpy.context.object, M_ACCENT); loop.name = "BottleLoop"
loop.rotation_euler[0] = math.radians(90); loop.rotation_euler[1] = math.radians(8)

# Measure tick marks on label right side (front -Y), small cream bars against sleeve? Use accent bars on label
for i, z in enumerate((0.095, 0.105, 0.115)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0.022, -0.0493, z))
    tick = add_obj(bpy.context.object, M_ACCENT); tick.name = "BottleTick%d" % i
    tick.scale = (0.004, 0.0015, 0.0012)

# Save blend
bpy.ops.wm.save_as_mainfile(filepath=BLEND)

# Preview scene
ground_mat = make_mat("PreviewGround", (58, 76, 48), 0.98)
bpy.ops.mesh.primitive_plane_add(size=4, location=(0, 0, -0.004))
ground = bpy.context.object; ground.name = "PreviewGround"; ground.data.materials.append(ground_mat)

cam_data = bpy.data.cameras.new("PreviewCam"); cam = bpy.data.objects.new("PreviewCam", cam_data)
scene.collection.objects.link(cam)
cam.location = (0.33, -0.62, 0.27)
target = Vector((0.0, 0.0, 0.145))
cam.rotation_mode = 'QUATERNION'
cam.rotation_quaternion = (target - cam.location).to_track_quat('-Z', 'Y')
cam_data.lens = 58
scene.camera = cam

sun_data = bpy.data.lights.new("PreviewSun", 'SUN'); sun_data.energy = 3.0; sun_data.angle = math.radians(6)
sun = bpy.data.objects.new("PreviewSun", sun_data); scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(55), math.radians(15), math.radians(-35))
area_data = bpy.data.lights.new("PreviewFill", 'AREA'); area_data.energy = 80; area_data.size = 2.5
area = bpy.data.objects.new("PreviewFill", area_data); scene.collection.objects.link(area)
area.location = (-1.0, -0.6, 1.2); area.rotation_euler = (math.radians(45), 0, math.radians(50))

world = bpy.data.worlds.new("PreviewWorld"); scene.world = world; world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.055, 0.07, 0.09, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.7

scene.render.engine = 'BLENDER_EEVEE'
try: scene.eevee.taa_render_samples = 48
except Exception: pass
scene.render.resolution_x = 1000; scene.render.resolution_y = 1000; scene.render.resolution_percentage = 100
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
print("BOTTLE_OBJECTS", len(OBJS)); print("GLB", GLB); print("PREVIEW", PREVIEW)
