import bpy
import blf
import gpu


_BLENDER_VERSION = bpy.app.version


# Blender 5.0 moved UV selection from the UV layer to the mesh loop.
if _BLENDER_VERSION >= (5, 0, 0):
	def get_uv_loop_selection(loop, _uv_layer):
		return loop.uv_select_vert, loop.uv_select_edge


	def set_uv_loop_selection(loop, _uv_layer, selection):
		loop.uv_select_vert, loop.uv_select_edge = selection


	def is_uv_loop_selected(loop, _uv_layer):
		return loop.uv_select_vert


	def set_uv_loop_selected(loop, _uv_layer, selected):
		loop.uv_select_vert = selected
else:
	def get_uv_loop_selection(loop, uv_layer):
		uv_loop = loop[uv_layer]
		return uv_loop.select, uv_loop.select_edge


	def set_uv_loop_selection(loop, uv_layer, selection):
		loop[uv_layer].select, loop[uv_layer].select_edge = selection


	def is_uv_loop_selected(loop, uv_layer):
		return loop[uv_layer].select


	def set_uv_loop_selected(loop, uv_layer, selected):
		loop[uv_layer].select = selected


def is_uv_face_selected(face, uv_layer):
	return all(is_uv_loop_selected(loop, uv_layer) for loop in face.loops)


def set_uv_face_selected(face, uv_layer, selected):
	for loop in face.loops:
		set_uv_loop_selected(loop, uv_layer, selected)


def set_font_size(font_id, font_size):
	# Blender 3.6 removed the DPI argument from blf.size().
	if _BLENDER_VERSION < (3, 6, 0):
		blf.size(font_id, font_size, 72)
	else:
		blf.size(font_id, font_size)


def create_gpu_shader(legacy_vertex_source, legacy_fragment_source, vertex_source, fragment_source):
	# Blender 3.3 introduced GPUShaderCreateInfo for custom shaders.
	if _BLENDER_VERSION < (3, 3, 0):
		return gpu.types.GPUShader(legacy_vertex_source, legacy_fragment_source)

	vert_out = gpu.types.GPUStageInterfaceInfo("my_interface")
	vert_out.smooth('VEC3', "pos")

	shader_info = gpu.types.GPUShaderCreateInfo()
	shader_info.push_constant('FLOAT', "pos_x_min")
	shader_info.push_constant('FLOAT', "pos_x_max")
	shader_info.vertex_in(0, 'VEC2', "position")
	shader_info.vertex_out(vert_out)
	shader_info.fragment_out(0, 'VEC4', "FragColor")
	shader_info.vertex_source(vertex_source)
	shader_info.fragment_source(fragment_source)

	return gpu.shader.create_from_info(shader_info)


def ensure_corner_byte_color_attribute(mesh_data, name):
	# Blender 3.3 replaced legacy vertex colors with color attributes.
	if name not in mesh_data.vertex_colors:
		if _BLENDER_VERSION < (3, 3, 0):
			bpy.ops.mesh.vertex_color_add()
			mesh_data.vertex_colors.active.name = name
		else:
			bpy.ops.geometry.color_attribute_add(domain='CORNER', data_type='BYTE_COLOR')
			mesh_data.attributes.active_color.name = name

	mesh_data.vertex_colors[name].active = True


def remove_color_attribute(mesh_data, name):
	if name not in mesh_data.vertex_colors:
		return

	mesh_data.vertex_colors[name].active = True
	if _BLENDER_VERSION < (3, 3, 0):
		bpy.ops.mesh.vertex_color_remove()
	else:
		bpy.ops.geometry.color_attribute_remove()
