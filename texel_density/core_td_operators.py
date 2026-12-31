import bpy
import bmesh
import math
from datetime import datetime
from . import utils
import numpy as np
import ctypes
from contextlib import contextmanager

from . import utils
from .cpp_interface import TDCoreWrapper

# Calculate TD for selected polygons
class TexelDensityCheck(bpy.types.Operator):
	"""Calculate TD for selected objects/faces"""
	bl_idname = "object.texel_density_check"
	bl_label = "Calculate TD"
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
		bm = bmesh.new()

		try:
			tdcore_lib = TDCoreWrapper() if utils.get_preferences().calculation_backend == 'CPP' else None
			version = bpy.app.version

			bpy.ops.object.mode_set(mode='OBJECT')

			area = 0.0
			local_area_list = []
			local_td_list = []

			for obj in start_selected_obj:
				if obj.type != 'MESH' or len(obj.data.uv_layers) == 0 or len(obj.data.polygons) == 0:
					continue

				bpy.ops.object.select_all(action='DESELECT')
				context.view_layer.objects.active = obj
				obj.select_set(True)

				mesh_data = obj.data
				face_count = len(mesh_data.polygons)

				if start_mode == 'OBJECT' or not td.selected_faces:
					selected_faces = np.arange(face_count, dtype=np.int32)

				elif (context.area is not None and context.area.type == "IMAGE_EDITOR"
					and not context.scene.tool_settings.use_uv_select_sync):
					bm.clear()
					bm.from_mesh(mesh_data)
					bm.faces.ensure_lookup_table()
					if version < (5, 0, 0):
						uv_layer = bm.loops.layers.uv.active
						selected_faces = np.array([f.index for f in bm.faces
							if f.select and all(loop[uv_layer].select for loop in f.loops)], dtype=np.int32)
					else:
						selected_faces = np.array([f.index for f in bm.faces
							if f.select and all(loop.uv_select_vert for loop in f.loops)], dtype=np.int32)
				else:
					selected_faces = np.array([p.index for p in mesh_data.polygons if p.select], dtype=np.int32)

				if selected_faces.size == 0:
					continue

				face_td_area_array = np.array(utils.calculate_td_area_to_list(tdcore_lib), dtype=np.float32)

				selected_areas = face_td_area_array[selected_faces, 1]
				selected_densities = face_td_area_array[selected_faces, 0]

				local_area = selected_areas.sum()

				if local_area == 0:
					local_texel_density = 0.0001
				else:
					weights = selected_areas / local_area
					local_texel_density = np.dot(selected_densities, weights)

				local_area_list.append(local_area)
				local_td_list.append(local_texel_density)
				area += local_area

			if area > 0:
				local_area_np = np.array(local_area_list, dtype=np.float32)
				local_td_np = np.array(local_td_list, dtype=np.float32)
				texel_density = np.dot(local_td_np, local_area_np / area)

				td.uv_space = '%.4f' % round(area * 100, 4)
				td.density = '%.3f' % round(texel_density, 3)

			else:
				self.report({'INFO'}, "No Faces Selected or UV Area is Very Small")
				td.uv_space = '0'
				td.density = '0'
		finally:
			bm.free()

			# Restore original selection and mode even if a backend fails
			if context.object is not None and context.object.mode != 'OBJECT':
				bpy.ops.object.mode_set(mode='OBJECT')
			bpy.ops.object.select_all(action='DESELECT')
			for obj in need_select_again_obj:
				obj.select_set(True)

			context.view_layer.objects.active = start_active_obj
			if start_mode != 'OBJECT':
				bpy.ops.object.mode_set(mode=start_mode)

		utils.print_execution_time("Calculate TD", start_time)
		return {'FINISHED'}


# Set TD
class TexelDensitySet(bpy.types.Operator):
	"""Sets texel density for selected UV islands based on target value"""
	bl_idname = "object.texel_density_set"
	bl_label = "Set TD"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		start_time = datetime.now()
		td = context.scene.td
		start_active_obj = context.active_object

		if start_active_obj is None:
			return {"CANCELLED"}

		if context.area is None or context.screen is None or context.window is None:
			self.report({'WARNING'}, "Set TD requires a window with an active editor")
			return {'CANCELLED'}

		if len(context.selected_objects) == 0:
			start_active_obj.select_set(True)

		start_mode = start_active_obj.mode
		need_select_again_obj = list(context.selected_objects)
		start_selected_obj = list(context.objects_in_mode if start_mode == 'EDIT' else context.selected_objects)
		start_sync_selection = context.scene.tool_settings.use_uv_select_sync
		sync_from_uv = context.area.type == 'IMAGE_EDITOR'

		density_new_value = 0.0

		# Parse input TD value
		if td.density_set not in {"Double", "Half"}:
			try:
				density_new_value = float(td.density_set)
			except Exception:
				self.report({'INFO'}, "Density value is wrong")
				return {'CANCELLED'}

		mesh_states = {
			obj: _snapshot_mesh_state(obj.data)
			for obj in start_selected_obj
			if obj.type == 'MESH' and len(obj.data.uv_layers) > 0 and len(obj.data.polygons) > 0
		}

		try:
			bpy.ops.object.mode_set(mode='OBJECT')

			try:
				with _uv_editor_context(context) as (uv_space, anchor_cursor_loc):
					start_cursor_loc = _get_normalized_uv_cursor(uv_space)
					start_pivot_mode = uv_space.pivot_point

					for obj in start_selected_obj:
						if obj.type != 'MESH' or len(obj.data.uv_layers) == 0 or len(obj.data.polygons) == 0:
							continue

						bpy.ops.object.select_all(action='DESELECT')
						context.view_layer.objects.active = obj
						obj.select_set(True)

						mesh_data = obj.data
						mesh_state = mesh_states[obj]

						try:
							bpy.ops.object.mode_set(mode='EDIT')

							if sync_from_uv and not context.scene.tool_settings.use_uv_select_sync:
								utils.sync_uv_selection()

							if start_mode == 'OBJECT' or not td.selected_faces:
								bpy.ops.mesh.reveal()
								bpy.ops.mesh.select_all(action='SELECT')

							# Set pivot anchor if needed
							if td.rescale_anchor != 'SELECTION':
								uv_space.pivot_point = 'CURSOR'

							cursor_locations = {
								'UV_CENTER': (0.5, 0.5),
								'UV_LEFT_TOP': (0, 1),
								'UV_LEFT_BOTTOM': (0, 0),
								'UV_RIGHT_TOP': (1, 1),
								'UV_RIGHT_BOTTOM': (1, 0),
								'2D_CURSOR': anchor_cursor_loc
							}
							if td.rescale_anchor in cursor_locations:
								bpy.ops.uv.cursor_set(location=cursor_locations[td.rescale_anchor])

							if not context.scene.tool_settings.use_uv_select_sync:
								bpy.ops.uv.select_all(action='SELECT')

							context.scene.tool_settings.use_uv_select_sync = False

							if td.set_method == 'EACH':
								bpy.ops.uv.average_islands_scale()

							bpy.ops.object.texel_density_check()

							try:
								density_current_value = float(td.density)
								if density_current_value < 0.0001:
									density_current_value = 0.0001
							except Exception:
								density_current_value = 1.0

							if td.density_set == "Double":
								scale_fac = 2.0
							elif td.density_set == "Half":
								scale_fac = 0.5
							else:
								scale_fac = density_new_value / density_current_value

							bpy.ops.transform.resize(value=(scale_fac, scale_fac, 1))

						finally:
							context.scene.tool_settings.use_uv_select_sync = start_sync_selection
							uv_space.pivot_point = start_pivot_mode
							_set_normalized_uv_cursor(uv_space, start_cursor_loc)

							if context.object is not None and context.object.mode == 'EDIT':
								_restore_edit_mesh_state(mesh_data, mesh_state)
							if context.object is not None and context.object.mode != 'OBJECT':
								bpy.ops.object.mode_set(mode='OBJECT')
							_restore_mesh_state(mesh_data, mesh_state)
			except _UVContextError as error:
				self.report({'WARNING'}, str(error))
				return {'CANCELLED'}
		finally:
			# Restore original selection and mode even if an operator fails
			if context.object is not None and context.object.mode != 'OBJECT':
				bpy.ops.object.mode_set(mode='OBJECT')
			bpy.ops.object.select_all(action='DESELECT')
			for obj in need_select_again_obj:
				obj.select_set(True)

			context.view_layer.objects.active = start_active_obj
			if start_mode != 'OBJECT':
				bpy.ops.object.mode_set(mode=start_mode)

		# Final TD check only after successful completion and context restoration
		bpy.ops.object.texel_density_check()
		utils.print_execution_time("Set TD", start_time)
		return {'FINISHED'}


class _UVContextError(Exception):
	pass


@contextmanager
def _uv_editor_context(context):
	"""Provide a UV editor without permanently changing the user's workspace."""
	uv_areas = [
		area for area in context.screen.areas
		if area.type == 'IMAGE_EDITOR' and area.ui_type == 'UV'
	]

	if context.area.type == 'IMAGE_EDITOR' and context.area.ui_type == 'UV':
		uv_area = context.area
	elif uv_areas:
		uv_area = uv_areas[0]
	else:
		uv_area = context.area

	change_area_type = uv_area.type != 'IMAGE_EDITOR'
	original_area_type = uv_area.type
	original_ui_type = uv_area.ui_type
	uv_space = None
	original_space_mode = None
	original_image = None

	if not change_area_type:
		uv_space = uv_area.spaces.active
		original_space_mode = uv_space.mode
		original_image = uv_space.image

	try:
		if change_area_type:
			uv_area.type = 'IMAGE_EDITOR'
			uv_area.ui_type = 'UV'
		elif uv_area.ui_type != 'UV':
			uv_area.ui_type = 'UV'

		if uv_space is None:
			uv_space = uv_area.spaces.active
			original_space_mode = uv_space.mode
			original_image = uv_space.image

		if original_image is not None and original_image.name == 'Render Result':
			uv_space.image = None

		if uv_space.mode != 'UV':
			uv_space.mode = 'UV'

		anchor_cursor_loc = _get_normalized_uv_cursor(uv_space) if uv_areas else (0, 0)
		region = next((region for region in uv_area.regions if region.type == 'WINDOW'), None)
		if region is None:
			raise _UVContextError("No suitable UV editor region is available")

		with context.temp_override(area=uv_area, region=region):
			yield uv_space, anchor_cursor_loc
	finally:
		if uv_space is not None:
			if uv_space.image != original_image:
				uv_space.image = original_image
			if uv_space.mode != original_space_mode:
				uv_space.mode = original_space_mode

		if change_area_type:
			uv_area.type = original_area_type
		elif uv_area.ui_type != original_ui_type:
			uv_area.ui_type = original_ui_type


def _snapshot_mesh_state(mesh_data):
	"""Capture mesh and UV selection, including hidden geometry."""
	if mesh_data.is_editmode:
		bm = bmesh.from_edit_mesh(mesh_data)
		try:
			state = {
				'vertices': [(vertex.select, vertex.hide) for vertex in bm.verts],
				'edges': [(edge.select, edge.hide) for edge in bm.edges],
				'faces': [(face.select, face.hide) for face in bm.faces],
			}
		finally:
			bm.free()
	else:
		state = {
			'vertices': [(vertex.select, vertex.hide) for vertex in mesh_data.vertices],
			'edges': [(edge.select, edge.hide) for edge in mesh_data.edges],
			'faces': [(face.select, face.hide) for face in mesh_data.polygons],
		}

	state['uv'] = _snapshot_uv_selection(mesh_data)
	return state


def _snapshot_uv_selection(mesh_data):
	if not mesh_data.uv_layers:
		return None

	bm = bmesh.from_edit_mesh(mesh_data) if mesh_data.is_editmode else bmesh.new()
	try:
		if not mesh_data.is_editmode:
			bm.from_mesh(mesh_data)
		bm.faces.ensure_lookup_table()
		uv_layer = None if bpy.app.version >= (5, 0, 0) else bm.loops.layers.uv.active
		selection = [None] * len(mesh_data.loops)

		for face in bm.faces:
			for loop, loop_index in zip(face.loops, mesh_data.polygons[face.index].loop_indices):
				if bpy.app.version >= (5, 0, 0):
					selection[loop_index] = (loop.uv_select_vert, loop.uv_select_edge)
				else:
					selection[loop_index] = (loop[uv_layer].select, loop[uv_layer].select_edge)

		return selection
	finally:
		bm.free()


def _restore_bmesh_uv_selection(bm, mesh_data, selection):
	if selection is None:
		return

	uv_layer = None if bpy.app.version >= (5, 0, 0) else bm.loops.layers.uv.active

	for face in bm.faces:
		for loop, loop_index in zip(face.loops, mesh_data.polygons[face.index].loop_indices):
			selected, selected_edge = selection[loop_index]
			if bpy.app.version >= (5, 0, 0):
				loop.uv_select_vert = selected
				loop.uv_select_edge = selected_edge
			else:
				loop[uv_layer].select = selected
				loop[uv_layer].select_edge = selected_edge


def _restore_uv_selection(mesh_data, selection):
	if selection is None:
		return

	bm = bmesh.new()
	try:
		bm.from_mesh(mesh_data)
		bm.faces.ensure_lookup_table()
		_restore_bmesh_uv_selection(bm, mesh_data, selection)
		bm.to_mesh(mesh_data)
	finally:
		bm.free()


def _restore_edit_mesh_state(mesh_data, state):
	bm = bmesh.from_edit_mesh(mesh_data)
	try:
		bm.verts.ensure_lookup_table()
		bm.edges.ensure_lookup_table()
		bm.faces.ensure_lookup_table()

		for vertex, (selected, hidden) in zip(bm.verts, state['vertices']):
			vertex.select = selected
			vertex.hide = hidden

		for edge, (selected, hidden) in zip(bm.edges, state['edges']):
			edge.select = selected
			edge.hide = hidden

		for face, (selected, hidden) in zip(bm.faces, state['faces']):
			face.select = selected
			face.hide = hidden

		_restore_bmesh_uv_selection(bm, mesh_data, state['uv'])
		bmesh.update_edit_mesh(mesh_data)
	finally:
		bm.free()


def _restore_mesh_state(mesh_data, state):
	_restore_uv_selection(mesh_data, state['uv'])

	for vertex, (selected, hidden) in zip(mesh_data.vertices, state['vertices']):
		vertex.select = selected
		vertex.hide = hidden

	for edge, (selected, hidden) in zip(mesh_data.edges, state['edges']):
		edge.select = selected
		edge.hide = hidden

	for face, (selected, hidden) in zip(mesh_data.polygons, state['faces']):
		face.select = selected
		face.hide = hidden

	mesh_data.update()


def _set_normalized_uv_cursor(space, location):
	"""Restore normalized UV cursor coordinates without requiring edit mode."""
	uv_editor = space.uv_editor
	show_pixel_coords = uv_editor.show_pixel_coords

	try:
		uv_editor.show_pixel_coords = False
		space.cursor_location = location
	finally:
		uv_editor.show_pixel_coords = show_pixel_coords


def _get_normalized_uv_cursor(space):
	"""Return the 2D cursor location in normalized UV coordinates."""
	uv_editor = space.uv_editor
	show_pixel_coords = uv_editor.show_pixel_coords

	if not show_pixel_coords:
		return space.cursor_location.copy()

	try:
		uv_editor.show_pixel_coords = False
		return space.cursor_location.copy()
	finally:
		uv_editor.show_pixel_coords = show_pixel_coords


classes = (
	TexelDensityCheck,
	TexelDensitySet,
)


def register():
	for cls in classes:
		bpy.utils.register_class(cls)


def unregister():
	for cls in reversed(classes):
		bpy.utils.unregister_class(cls)
