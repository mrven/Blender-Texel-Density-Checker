import bpy
import bmesh
import math
import blf
import random
import bpy_extras.mesh_utils
import numpy as np

from gpu_extras.batch import batch_for_shader
from bpy.props import StringProperty
from datetime import datetime

from . import compat
from . import utils
from . import props
from .constants import *
from .cpp_interface import TDCoreWrapper
from .core_td_operators import _snapshot_mesh_state, _restore_edit_mesh_state, _restore_mesh_state


def _get_target_td_color(value, target, tolerance):
	status = utils.get_target_td_status(value, target, tolerance)
	if status < 0:
		return TD_TARGET_BELOW_COLOR
	if status > 0:
		return TD_TARGET_ABOVE_COLOR
	return TD_TARGET_IN_RANGE_COLOR


def _get_uv_bounds_color(face, uv_layer):
	"""Return blue for faces inside the 0-1 UV tile and red for faces outside it."""
	inside = all(
		-UV_BOUNDS_EPSILON <= loop[uv_layer].uv.x <= 1.0 + UV_BOUNDS_EPSILON
		and -UV_BOUNDS_EPSILON <= loop[uv_layer].uv.y <= 1.0 + UV_BOUNDS_EPSILON
		for loop in face.loops
	)
	return UV_BOUNDS_INSIDE_COLOR if inside else UV_BOUNDS_OUTSIDE_COLOR


# Draw Reference Gradient Line for Color Visualizer
def draw_callback_px(_, __):
	td = bpy.context.scene.td

	# Get Parameters
	region = bpy.context.region
	screen_texel_x = 2 / region.width  # 2 because Screen Space -1.0 to 1.0
	screen_texel_y = 2 / region.height

	font_size = 12
	offset_x = int(bpy.context.preferences.addons[__package__].preferences.offset_x)
	offset_y = int(bpy.context.preferences.addons[__package__].preferences.offset_y)
	anchor_pos = bpy.context.preferences.addons[__package__].preferences.anchor_pos
	font_id = 0

	compat.set_font_size(font_id, font_size)

	blf.color(font_id, 1, 1, 1, 1)

	bake_min_value = 0
	bake_max_value = 0

	if td.bake_vc_mode in {"TD_FACES_TO_VC", "TD_ISLANDS_TO_VC"}:
		bake_min_value = float(td.bake_vc_min_td)
		bake_max_value = float(td.bake_vc_max_td)

	elif td.bake_vc_mode == "UV_SPACE_TO_VC":
		bake_min_value = float(td.bake_vc_min_space)
		bake_max_value = float(td.bake_vc_max_space)

	elif td.bake_vc_mode == 'DISTORTION':
		# Calculate Min/Max for range
		bake_min_value = 100 - float(td.bake_vc_distortion_range)
		if bake_min_value < 0:
			bake_min_value = 0
		bake_max_value = 100 + float(td.bake_vc_distortion_range)

	# Number of Symbols after Point for TD Values for Gradient
	if abs(bake_max_value - bake_min_value) <= 3:
		bake_value_precision = 5
	elif abs(bake_max_value - bake_min_value) <= 12:
		bake_value_precision = 4
	elif abs(bake_max_value - bake_min_value) <= 25:
		bake_value_precision = 3
	elif abs(bake_max_value - bake_min_value) <= 50:
		bake_value_precision = 2
	else:
		bake_value_precision = 1

	# Calculate Text Position from Anchor.
	# Anchor and offset set in Preferences
	if anchor_pos == 'LEFT_BOTTOM':
		font_start_pos_x = 0 + offset_x
		font_start_pos_y = 0 + offset_y
	elif anchor_pos == 'LEFT_TOP':
		font_start_pos_x = 0 + offset_x
		font_start_pos_y = region.height - offset_y - 15
	elif anchor_pos == 'RIGHT_BOTTOM':
		font_start_pos_x = region.width - offset_x - 250
		font_start_pos_y = 0 + offset_y
	else:
		font_start_pos_x = region.width - offset_x - 250
		font_start_pos_y = region.height - offset_y - 15

	# Draw TD Values (Text) in Viewport via BLF
	blf.position(font_id, font_start_pos_x, font_start_pos_y + 18, 0)
	blf.draw(font_id, str(round(bake_min_value, bake_value_precision)))

	blf.position(font_id, font_start_pos_x + 115, font_start_pos_y + 18, 0)
	blf.draw(font_id, str(round((bake_max_value - bake_min_value) * 0.5 + bake_min_value, bake_value_precision)))

	blf.position(font_id, font_start_pos_x + 240, font_start_pos_y + 18, 0)
	blf.draw(font_id, str(round(bake_max_value, bake_value_precision)))

	blf.position(font_id, font_start_pos_x + 52, font_start_pos_y - 15, 0)
	blf.draw(font_id, str(round((bake_max_value - bake_min_value) * 0.25 + bake_min_value, bake_value_precision)))

	blf.position(font_id, font_start_pos_x + 177, font_start_pos_y - 15, 0)
	blf.draw(font_id, str(round((bake_max_value - bake_min_value) * 0.75 + bake_min_value, bake_value_precision)))

	# Gradient Bounds with range 0.0 - 2.0
	gradient_line_width = 250
	gradient_line_height = 15

	gradient_x_min = screen_texel_x * offset_x
	gradient_x_max = screen_texel_x * (offset_x + gradient_line_width)
	gradient_y_min = screen_texel_y * offset_y
	gradient_y_max = screen_texel_y * (offset_y + gradient_line_height)

	# Calculate vertices coordinates relative from the anchor
	# And X Min/Max in Screen Space (-1.0 - 1.0). It's Transferring to shader
	if anchor_pos == 'LEFT_BOTTOM':
		vertices = (
			(-1.0 + gradient_x_min, -1.0 + gradient_y_max), (-1.0 + gradient_x_max, -1.0 + gradient_y_max),
			(-1.0 + gradient_x_min, -1.0 + gradient_y_min), (-1.0 + gradient_x_max, -1.0 + gradient_y_min))
		pos_x_min = -1.0 + gradient_x_min
		pos_x_max = -1.0 + gradient_x_max
	elif anchor_pos == 'LEFT_TOP':
		vertices = (
			(-1.0 + gradient_x_min, 1.0 - gradient_y_max), (-1.0 + gradient_x_max, 1.0 - gradient_y_max),
			(-1.0 + gradient_x_min, 1.0 - gradient_y_min), (-1.0 + gradient_x_max, 1.0 - gradient_y_min))
		pos_x_min = -1.0 + gradient_x_min
		pos_x_max = -1.0 + gradient_x_max
	elif anchor_pos == 'RIGHT_BOTTOM':
		vertices = (
			(1.0 - gradient_x_min, -1.0 + gradient_y_max), (1.0 - gradient_x_max, -1.0 + gradient_y_max),
			(1.0 - gradient_x_min, -1.0 + gradient_y_min), (1.0 - gradient_x_max, -1.0 + gradient_y_min))
		pos_x_min = 1.0 - gradient_x_max
		pos_x_max = 1.0 - gradient_x_min
	else:
		vertices = (
			(1.0 - gradient_x_min, 1.0 - gradient_y_max), (1.0 - gradient_x_max, 1.0 - gradient_y_max),
			(1.0 - gradient_x_min, 1.0 - gradient_y_min), (1.0 - gradient_x_max, 1.0 - gradient_y_min))
		pos_x_min = 1.0 - gradient_x_max
		pos_x_max = 1.0 - gradient_x_min

	# Set Shader Parameters and Draw
	indices = ((0, 1, 2), (2, 1, 3))

	shader = compat.create_gpu_shader(
		VERTEX_SHADER_TEXT_3_0,
		FRAGMENT_SHADER_TEXT_3_0,
		VERTEX_SHADER_TEXT_3_3,
		FRAGMENT_SHADER_TEXT_3_3,
	)
	batch = batch_for_shader(shader, 'TRIS', {"position": vertices}, indices=indices)

	shader.bind()
	shader.uniform_float("pos_x_min", pos_x_min)
	shader.uniform_float("pos_x_max", pos_x_max)
	batch.draw(shader)


# Assign of Checker Material
class CheckerAssign(bpy.types.Operator):
	"""Assign of checker material"""
	bl_idname = "object.texel_density_material_assign"
	bl_label = "Assign Checker Material"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		start_time = datetime.now()
		td = context.scene.td

		start_active_obj = context.active_object

		if start_active_obj is None:
			return {"CANCELLED"}

		start_mode = start_active_obj.mode

		if len(context.selected_objects) == 0:
			start_active_obj.select_set(True)

		need_select_again_obj = list(context.selected_objects)
		start_selected_obj = list(context.objects_in_mode if start_mode == 'EDIT' else context.selected_objects)
		mesh_states = {
			obj: _snapshot_mesh_state(obj.data)
			for obj in start_selected_obj
			if obj.type == 'MESH'
		}

		# Get texture size from panel
		checker_resolution_x, checker_resolution_y = utils.get_texture_resolution()

		if td.checker_type == 'CUSTOM':
			checker_texture = td.checker_custom_image
			if checker_texture is None:
				self.report({'ERROR'}, "Select a custom checker image")
				return {'CANCELLED'}
		else:
			# Get or create generated checker texture
			checker_texture = next((tex for tex in bpy.data.images if tex.is_td_texture), None)
			if not checker_texture:
				checker_texture = bpy.data.images.new(
					TD_MATERIAL_NAME,
					width=checker_resolution_x,
					height=checker_resolution_y)
				checker_texture.is_td_texture = True
			else:
				checker_texture.generated_width = checker_resolution_x
				checker_texture.generated_height = checker_resolution_y

			checker_texture.generated_type = td.checker_type

		# Get or create checker material
		td_checker_material = next((mat for mat in bpy.data.materials if mat.is_td_material), None)
		if not td_checker_material:
			td_checker_material = bpy.data.materials.new(TD_MATERIAL_NAME)
			td_checker_material.is_td_material = True
			td_checker_material.use_nodes = True

			nodes = td_checker_material.node_tree.nodes
			links = td_checker_material.node_tree.links
			nodes.clear()

			output_node = nodes.new('ShaderNodeOutputMaterial')
			output_node.location = (300, 200)

			bsdf = nodes.new('ShaderNodeBsdfPrincipled')
			bsdf.location = (0, 200)
			links.new(bsdf.outputs['BSDF'], output_node.inputs['Surface'])

			mix_node = nodes.new('ShaderNodeMixRGB')
			mix_node.location = (-200, 200)
			mix_node.blend_type = 'COLOR'
			mix_node.inputs['Fac'].default_value = 1.0
			links.new(mix_node.outputs['Color'], bsdf.inputs['Base Color'])

			tex_node = nodes.new('ShaderNodeTexImage')
			tex_node.location = (-500, 300)
			tex_node.interpolation = 'Closest'
			links.new(tex_node.outputs['Color'], mix_node.inputs['Color1'])

			vc_node = nodes.new('ShaderNodeAttribute')
			vc_node.location = (-500, 0)
			vc_node.attribute_name = TD_VC_NAME
			links.new(vc_node.outputs['Color'], mix_node.inputs['Color2'])

			uv_map = nodes.new('ShaderNodeUVMap')
			uv_map.location = (-1000, 220)

			mapping = nodes.new('ShaderNodeMapping')
			mapping.location = (-800, 300)
			mapping.inputs['Scale'].default_value[0] = float(td.checker_uv_scale)
			mapping.inputs['Scale'].default_value[1] = float(td.checker_uv_scale)

			links.new(uv_map.outputs['UV'], mapping.inputs['Vector'])
			links.new(mapping.outputs['Vector'], tex_node.inputs['Vector'])

		tex_node = next((node for node in td_checker_material.node_tree.nodes if node.type == 'TEX_IMAGE'), None)
		if tex_node:
			tex_node.image = checker_texture

		bm = bmesh.new()

		try:
			bpy.ops.object.mode_set(mode='OBJECT')

			if td.checker_method == 'STORE':
				for obj in start_selected_obj:
					if obj.type != 'MESH' or obj.td_settings:
						continue
					bm.clear()
					bm.from_mesh(obj.data)
					bm.faces.ensure_lookup_table()
					for face in bm.faces:
						obj.td_settings.add().mat_index = face.material_index

			# Remove all materials if REPLACE method
			if td.checker_method == 'REPLACE':
				for obj in start_selected_obj:
					if obj.type == 'MESH':
						obj.data.materials.clear()
						obj.data.materials.append(td_checker_material)

			# For STORE method, only assign if not already assigned
			if td.checker_method == 'STORE':
				for obj in start_selected_obj:
					if obj.type != 'MESH':
						continue

					if any(mat and mat.is_td_material for mat in obj.data.materials):
						continue

					bpy.ops.object.select_all(action='DESELECT')
					context.view_layer.objects.active = obj
					obj.select_set(True)

					obj.data.materials.append(td_checker_material)
					mat_index = len(obj.data.materials) - 1
					bpy.ops.object.mode_set(mode='EDIT')
					try:
						bpy.ops.mesh.reveal()
						bpy.ops.mesh.select_all(action='SELECT')
						obj.active_material_index = mat_index
						bpy.ops.object.material_slot_assign()
					finally:
						if obj.data.is_editmode:
							_restore_edit_mesh_state(obj.data, mesh_states[obj])
						if context.object is not None and context.object.mode != 'OBJECT':
							bpy.ops.object.mode_set(mode='OBJECT')
						_restore_mesh_state(obj.data, mesh_states[obj])
		finally:
			bm.free()

			# Restore original selection and mode even if material assignment fails
			if context.object is not None and context.object.mode != 'OBJECT':
				bpy.ops.object.mode_set(mode='OBJECT')
			bpy.ops.object.select_all(action='DESELECT')
			for obj in need_select_again_obj:
				obj.select_set(True)

			context.view_layer.objects.active = start_active_obj
			if start_mode != 'OBJECT':
				bpy.ops.object.mode_set(mode=start_mode)

		utils.print_execution_time("Assign of Checker Material", start_time)
		return {'FINISHED'}


# Restore Real Materials
class CheckerRestore(bpy.types.Operator):
	"""Restores original materials saved before applying the checker material"""
	bl_idname = "object.texel_density_material_restore"
	bl_label = "Restore Materials"
	bl_options = {'REGISTER'}

	def execute(self, context):
		start_time = datetime.now()

		start_active_obj = context.active_object

		if start_active_obj is None:
			return {"CANCELLED"}

		start_mode = context.object.mode

		if len(bpy.context.selected_objects) == 0:
			start_active_obj.select_set(True)

		need_select_again_obj = context.selected_objects
		start_selected_obj = context.objects_in_mode if start_mode == 'EDIT' else context.selected_objects

		bpy.ops.object.mode_set(mode='OBJECT')

		bm = bmesh.new()

		for obj in start_selected_obj:
			if obj.type != 'MESH':
				continue

			context.view_layer.objects.active = obj
			obj.select_set(True)

			if len(obj.td_settings) > 0:
				# Get material indices
				mat_indices = np.fromiter((s.mat_index for s in obj.td_settings), dtype=np.int32)

				# Restore material indices
				bm.clear()
				bm.from_mesh(obj.data)
				bm.faces.ensure_lookup_table()

				for face, mat_index in zip(bm.faces, mat_indices):
					face.material_index = int(mat_index)

				bm.to_mesh(obj.data)

				# Clear stored settings
				obj.td_settings.clear()

			# Remove TD material(s)
			mats = obj.data.materials
			remove_indices = [i for i, m in enumerate(mats) if m and m.is_td_material]

			for i in reversed(remove_indices):
				mats.pop(index=i)

		bm.free()

		# Restore original selection and mode
		bpy.ops.object.select_all(action='DESELECT')
		for obj in need_select_again_obj:
			obj.select_set(True)

		context.view_layer.objects.active = start_active_obj
		if start_mode == 'EDIT':
			bpy.ops.object.mode_set(mode='EDIT')

		utils.print_execution_time("Restore Materials", start_time)
		return {'FINISHED'}


# Clear Saved Real Materials assignment from Objects
class ClearSavedMaterials(bpy.types.Operator):
	"""Clear original materials assignment saved before applying the checker material"""
	bl_idname = "object.texel_density_material_clear"
	bl_label = "Clear Stored Materials"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		start_time = datetime.now()

		start_active_obj = context.active_object

		if start_active_obj is None:
			return {"CANCELLED"}

		start_mode = context.object.mode

		if len(bpy.context.selected_objects) == 0:
			start_active_obj.select_set(True)

		start_selected_obj = context.objects_in_mode if start_mode == 'EDIT' else context.selected_objects

		bpy.ops.object.mode_set(mode='OBJECT')

		for obj in start_selected_obj:
			if obj.type == 'MESH':
				obj.td_settings.clear()

		if start_mode == 'EDIT':
			bpy.ops.object.mode_set(mode='EDIT')

		utils.print_execution_time("Clear Saved Materials", start_time)
		return {'FINISHED'}


# Bake TD to VC
class BakeTDToVC(bpy.types.Operator):
	"""Visualize TD/Islands/UV with vertex color"""
	bl_idname = "object.texel_density_vc_bake"
	bl_label = "Bake TD to Vertex Color"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		start_time = datetime.now()
		td = context.scene.td
		start_active_obj = context.active_object

		if start_active_obj is None:
			return {"CANCELLED"}

		if len(bpy.context.selected_objects) == 0:
			start_active_obj.select_set(True)

		start_mode = context.object.mode
		need_select_again_obj = context.selected_objects
		start_selected_obj = context.objects_in_mode if start_mode == 'EDIT' else context.selected_objects

		# Range for baking TD
		bake_vc_min_td = float(td.bake_vc_min_td)
		bake_vc_max_td = float(td.bake_vc_max_td)
		# Range for baking UV Space
		bake_vc_min_space = float(td.bake_vc_min_space)
		bake_vc_max_space = float(td.bake_vc_max_space)
		# Range for baking UV Distortion
		bake_vc_distortion_range = float(td.bake_vc_distortion_range)

		bpy.ops.object.mode_set(mode='OBJECT')

		# Calculate TD and UV Area for all objects
		td_area_map = {}

		tdcore_lib = TDCoreWrapper() if utils.get_preferences().calculation_backend == 'CPP' else None

		for obj in start_selected_obj:
			if obj.type != 'MESH' or len(obj.data.uv_layers) == 0 or len(obj.data.polygons) == 0:
				continue

			bpy.ops.object.select_all(action='DESELECT')
			context.view_layer.objects.active = obj
			obj.select_set(True)

			td_area_map[obj.name] = utils.calculate_td_area_to_list(tdcore_lib)

		# Automatic Min/Max TD
		if td.bake_vc_auto_min_max and (td.bake_vc_mode in {'TD_FACES_TO_VC', 'TD_ISLANDS_TO_VC'}):
			min_td = float('inf')
			max_td = float('-inf')

			for td_list in td_area_map.values():
				for td_val, _ in td_list:
					min_td = min(min_td, td_val)
					max_td = max(max_td, td_val)

			if min_td != float('inf') and max_td != float('-inf'):
				td.bake_vc_min_td = f"{min_td:.3f}"
				td.bake_vc_max_td = f"{max_td:.3f}"
				bake_vc_min_td = min_td
				bake_vc_max_td = max_td

		islands_by_object = {}
		group_by_island = {}
		if td.bake_vc_mode == "UV_ISLANDS_TO_VC" and td.uv_islands_to_vc_mode in {'MATCH', 'OVERLAP'}:
			objects_islands = []
			for obj in start_selected_obj:
				if obj.type != 'MESH' or len(obj.data.uv_layers) == 0 or len(obj.data.polygons) == 0:
					continue

				islands_list = bpy_extras.mesh_utils.mesh_linked_uv_islands(obj.data)
				islands_by_object[obj.name] = islands_list
				objects_islands.append((obj.name, obj.data, islands_list))

			group_by_island = utils.get_uv_island_overlap_groups(
				objects_islands,
				match_only=td.uv_islands_to_vc_mode == 'MATCH',
			)

		island_group_colors = {}
		color_hue_offset = random.random()
		color_index = 0
		bm = bmesh.new()

		for obj in start_selected_obj:
			if obj.type != 'MESH' or len(obj.data.uv_layers) == 0 or len(obj.data.polygons) == 0:
				continue

			bpy.ops.object.select_all(action='DESELECT')
			context.view_layer.objects.active = obj
			obj.select_set(True)

			mesh_data = obj.data

			start_selected_faces = None

			# Save selected faces
			if start_mode == "EDIT":
				start_selected_faces = np.array([
						p.index for p in mesh_data.polygons if p.select
					], dtype=np.int32)

			# Add vertex color group for visualization over material
			compat.ensure_corner_byte_color_attribute(mesh_data, TD_VC_NAME)

			# Get UV islands
			if td.bake_vc_mode == "UV_ISLANDS_TO_VC" and td.uv_islands_to_vc_mode in {'MATCH', 'OVERLAP'}:
				# Related islands from all selected objects share one color
				islands_list = islands_by_object[obj.name]
			elif td.bake_vc_mode in {'UV_ISLANDS_TO_VC', 'UV_SPACE_TO_VC', 'TD_ISLANDS_TO_VC', 'TARGET_TD_ISLANDS'}:
				# Overlapping islands like separated islands
				islands_list = utils.get_uv_islands()
			else:
				islands_list = []

			# Get TD and UV Area for each polygon (TD, Area)
			face_td_area_list = td_area_map.get(obj.name)

			if not face_td_area_list:
				continue

			bm.clear()
			bm.from_mesh(obj.data)
			bm.faces.ensure_lookup_table()

			color_layer = bm.loops.layers.color.get(TD_VC_NAME)

			# Calculate and assign color from TD to VC for each polygon
			if td.bake_vc_mode in {'TD_FACES_TO_VC', 'TARGET_TD_FACES'}:
				td_values = np.array(face_td_area_list, dtype=np.float32)[:, 0]
				if td.bake_vc_mode == 'TARGET_TD_FACES':
					colors = [_get_target_td_color(value, float(td.target_td), float(td.target_td_tolerance)) for value in td_values]
				else:
					colors = utils.value_to_color(td_values.tolist(), bake_vc_min_td, bake_vc_max_td, tdcore_lib)

				for face, color in zip(bm.faces, colors):
					for loop in face.loops:
						loop[color_layer] = color

			# Highlight faces outside the base 0-1 UV tile
			elif td.bake_vc_mode == 'UV_BOUNDS_TO_VC':
				uv_layer = bm.loops.layers.uv.active
				for face in bm.faces:
					color = _get_uv_bounds_color(face, uv_layer)
					for loop in face.loops:
						loop[color_layer] = color

			# Assign random color for each island
			elif td.bake_vc_mode == "UV_ISLANDS_TO_VC":
				for island_index, uv_island in enumerate(islands_list):
					group_id = group_by_island.get((obj.name, island_index))
					if group_id is not None and group_id in island_group_colors:
						color = island_group_colors[group_id]
					else:
						color = utils.get_island_color(color_index, color_hue_offset)
						color_index += 1
						if group_id is not None:
							island_group_colors[group_id] = color

					for face_id in uv_island:
						for loop in bm.faces[face_id].loops:
							loop[color_layer] = color

			# Calculate and assign color from UV area to VC for each island (UV areas sum of polygons of island)
			elif td.bake_vc_mode == "UV_SPACE_TO_VC":
				island_areas = []
				for uv_island in islands_list:
					island_area = 0
					for face_id in uv_island:
						island_area += face_td_area_list[face_id][1]

					# Convert island area value to percentage of area
					island_areas.append(island_area * 100)

				colors = utils.value_to_color(island_areas, bake_vc_min_space, bake_vc_max_space, tdcore_lib)

				for color, uv_island in zip(colors, islands_list):
					for face_id in uv_island:
						for loop in bm.faces[face_id].loops:
							loop[color_layer] = color

			# Calculate and assign color from TD to VC for each island (average TD between polygons of island)
			elif td.bake_vc_mode in {'TD_ISLANDS_TO_VC', 'TARGET_TD_ISLANDS'}:
				td_area_array = np.asarray(face_td_area_list, dtype=np.float32)
				td_vals = td_area_array[:, 0]
				uv_areas = td_area_array[:, 1]

				islands_td = np.array([
					np.dot(td_vals[island], uv_areas[island]) / max(uv_areas[island].sum(), 0.0001)
					for island in islands_list
				], dtype=np.float32)

				if td.bake_vc_mode == 'TARGET_TD_ISLANDS':
					colors = [_get_target_td_color(value, float(td.target_td), float(td.target_td_tolerance)) for value in islands_td]
				else:
					colors = utils.value_to_color(islands_td.tolist(), bake_vc_min_td, bake_vc_max_td, tdcore_lib)

				for color, uv_island in zip(colors, islands_list):
					for face_id in uv_island:
						for loop in bm.faces[face_id].loops:
							loop[color_layer] = color

			elif td.bake_vc_mode == 'DISTORTION':
				geom_areas = [p.area for p in mesh_data.polygons]
				uv_areas = [uv_area for _, uv_area in face_td_area_list]

				geom_area_total = sum(geom_areas)
				uv_area_total = sum(uv_areas)

				geom_area_total = max(geom_area_total, 0.0001)
				uv_area_total = max(uv_area_total, 0.0001)

				min_range = max(0, 1 - (bake_vc_distortion_range / 100))
				max_range = 1 + (bake_vc_distortion_range / 100)

				distortions = []

				for face, geom_area, uv_area in zip(bm.faces, geom_areas, uv_areas):
					uv_percent = uv_area / uv_area_total
					geom_percent = geom_area / geom_area_total
					distortion_ratio = uv_percent / geom_percent
					distortions.append(distortion_ratio)

				colors = utils.value_to_color(distortions, min_range, max_range, tdcore_lib)

				for color, face in zip(colors, bm.faces):
					for loop in face.loops:
						loop[color_layer] = color

			bm.to_mesh(obj.data)

			if start_mode == "EDIT" and start_selected_faces is not None:
				bpy.ops.object.mode_set(mode='EDIT')
				bpy.ops.mesh.select_all(action='DESELECT')
				bpy.ops.object.mode_set(mode='OBJECT')
				for face_id in start_selected_faces:
					mesh_data.polygons[face_id].select = True

		bm.free()

		# Restore original selection and mode
		bpy.ops.object.select_all(action='DESELECT')
		for obj in need_select_again_obj:
			obj.select_set(True)

		context.view_layer.objects.active = start_active_obj
		if start_mode == 'EDIT':
			bpy.ops.object.mode_set(mode='EDIT')

		# Activate VC shading when called from a 3D View
		shading = getattr(context.space_data, 'shading', None)
		if shading is not None:
			shading.color_type = 'VERTEX'
		if td.bake_vc_mode in {'TD_FACES_TO_VC', 'TD_ISLANDS_TO_VC', 'UV_SPACE_TO_VC', 'DISTORTION'}:
			props.show_gradient(self, context)

		utils.print_execution_time("Bake TD to VC", start_time)
		return {'FINISHED'}


# Clear Baked TD or UV area form VC
class ClearTDFromVC(bpy.types.Operator):
	"""Clear baked values from vertex colors"""
	bl_idname = "object.texel_density_vc_clear"
	bl_label = "Clear TD Vertex Colors"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		start_time = datetime.now()

		start_active_obj = context.active_object

		if start_active_obj is None:
			return {"CANCELLED"}

		start_mode = context.object.mode

		if len(bpy.context.selected_objects) == 0:
			start_active_obj.select_set(True)

		need_select_again_obj = context.selected_objects
		start_selected_obj = context.objects_in_mode if start_mode == 'EDIT' else context.selected_objects

		bpy.ops.object.mode_set(mode='OBJECT')

		for obj in start_selected_obj:
			if obj.type == 'MESH':
				bpy.ops.object.select_all(action='DESELECT')
				context.view_layer.objects.active = obj
				obj.select_set(True)

				# Delete vertex color for baked TD or UV area
				compat.remove_color_attribute(obj.data, TD_VC_NAME)

		# Restore original selection and mode
		bpy.ops.object.select_all(action='DESELECT')
		for obj in need_select_again_obj:
			obj.select_set(True)

		context.view_layer.objects.active = start_active_obj
		if start_mode == 'EDIT':
			bpy.ops.object.mode_set(mode='EDIT')

		utils.print_execution_time("Clear Baked TD from VC", start_time)
		return {'FINISHED'}


classes = (
	CheckerAssign,
	CheckerRestore,
	ClearSavedMaterials,
	BakeTDToVC,
	ClearTDFromVC,
)


def register():
	for cls in classes:
		bpy.utils.register_class(cls)


def unregister():
	for cls in reversed(classes):
		bpy.utils.unregister_class(cls)
