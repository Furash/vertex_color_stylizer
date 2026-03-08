from random import random
import bpy
import colorsys
from collections import defaultdict

bl_info = {
	# required
	'name': 'Vertex Color Stylizer',
	'blender': (5, 0, 0),
	'category': 'Object',
	# optional
	'version': (1, 0, 2),
	'author': 'pixelbutterfly.com',
	'description': 'Modify objects vertex color.',
	'doc_url': 'https://github.com/pixelbutterfly/vertex_color_stylizer',
}

# == GLOBAL VARIABLES
PROPS = [
	('randomness_intensity', bpy.props.FloatProperty(name='strength', default=.1, min=0, max=10, soft_min=0, soft_max=1)),
	('replaceR', bpy.props.BoolProperty(name='R', default=True)),
	('replaceG', bpy.props.BoolProperty(name='G', default=True)),
	('replaceB', bpy.props.BoolProperty(name='B', default=True)),
	('replaceA', bpy.props.BoolProperty(name='A', default=False)),
]

PROPS2 = [
	('randomness_intensity2', bpy.props.FloatProperty(name='strength', default=.1, min=0, max=10, soft_min=0, soft_max=1)),
	('replaceR2', bpy.props.BoolProperty(name='R', default=True)),
	('replaceG2', bpy.props.BoolProperty(name='G', default=True)),
	('replaceB2', bpy.props.BoolProperty(name='B', default=True)),
	('replaceA2', bpy.props.BoolProperty(name='A', default=False)),
]

PROPS3 = [
	('replaceR3', bpy.props.BoolProperty(name='R', default=True)),
	('replaceG3', bpy.props.BoolProperty(name='G', default=True)),
	('replaceB3', bpy.props.BoolProperty(name='B', default=True)),
	('replaceA3', bpy.props.BoolProperty(name='A', default=False)),
]

PROPS4 = [
	('tint_color', bpy.props.FloatVectorProperty(name='blend color', subtype='COLOR', default=(1.0, 0.0, 0.0, 1.0), min=0.0, max=1.0, size=4)),
	('tint_strength', bpy.props.FloatProperty(name='blend strength', default=.1, min=0, max=1, soft_min=0, soft_max=1)),
	('tint_mode', bpy.props.EnumProperty(
		items=[('MUL', 'Multiply', '', '', 0),
			   ('ADD', 'Add', '', '', 1),
			   ('SUB', 'Subtract', '', '', 2),
			   ('OVRL', 'Overlay', '', '', 3),
			   ('MIX', 'Mix', '', '', 4)],
		name='blend mode',
		default='MIX')),
]

# == HELPER FUNCTIONS

def _clamp(value):
	return max(0.0, min(1.0, value))


def _ensure_colors(mesh, create=True):
	"""Ensure mesh has color attributes. Returns active_color or None."""
	if len(mesh.color_attributes) == 0:
		if create:
			mesh.color_attributes.active = mesh.color_attributes.new(
				name="Col", type='BYTE_COLOR', domain='CORNER')
		else:
			return None
	return mesh.color_attributes.active_color


def _build_vertex_map(mesh):
	"""Map vertex indices to their loop indices."""
	vertex_map = defaultdict(list)
	for poly in mesh.polygons:
		for vert_index, loop_index in zip(poly.vertices, poly.loop_indices):
			vertex_map[vert_index].append(loop_index)
	return vertex_map


def _get_selected_verts(mesh):
	return [v for v in mesh.vertices if v.select]


def _get_selected_polys(mesh):
	return [p for p in mesh.polygons if p.select]


def _store_colors(vc):
	"""Store a copy of all vertex colors."""
	return [[c.color[0], c.color[1], c.color[2], c.color[3]] for c in vc.data]


def _apply_channel_mask(vc, old_colors, rR, rG, rB, rA):
	"""Revert channels where the replace flag is False."""
	for old, vert in zip(old_colors, vc.data):
		if not rR:
			vert.color[0] = old[0]
		if not rG:
			vert.color[1] = old[1]
		if not rB:
			vert.color[2] = old[2]
		if not rA:
			vert.color[3] = old[3]


def _average_poly_color(vc, poly):
	"""Return the average [R, G, B, A] for a polygon's loop corners."""
	r = g = b = a = 0.0
	for li in poly.loop_indices:
		c = vc.data[li].color
		r += c[0]
		g += c[1]
		b += c[2]
		a += c[3]
	n = poly.loop_total
	return [r / n, g / n, b / n, a / n]


def _randomize_hsv(r, g, b, a, intensity):
	"""Add random HSV noise to a color, return (newR, newG, newB, newA) tuple."""
	h, s, v = colorsys.rgb_to_hsv(r, g, b)
	h += (random() - .5) * (intensity / 1.6)
	s += (random() - .5) * (intensity / 3.0)
	v += (random() - .5) * (intensity / 5.0)
	a += (random() - .5) * (intensity / 5.0)
	nr, ng, nb = colorsys.hsv_to_rgb(h, s, v)
	return (nr, ng, nb, a)


def _blend_channel(base, tint, alpha, mode):
	"""Blend a single color channel using the given mode."""
	if mode == 'MUL':
		return (base * tint) * alpha + base * (1 - alpha)
	elif mode == 'ADD':
		return base + tint * alpha
	elif mode == 'SUB':
		return base - tint * alpha
	elif mode == 'OVRL':
		if base < .5:
			return (2 * base * tint * alpha) + ((1 - alpha) * base)
		else:
			return (1 - (2 * (1 - base) * (1 - tint) * alpha)) + ((1 - alpha) * base)
	elif mode == 'MIX':
		return base * (1 - alpha) + tint * alpha
	return base


def _blend_color_rgb(color_data, tint_color, mode):
	"""Apply blend mode to a color's RGB channels in-place."""
	alpha = tint_color[3]
	for ch in range(3):
		color_data[ch] = _blend_channel(color_data[ch], tint_color[ch], alpha, mode)


def _for_each_mesh(context, process_fn, create_colors=True):
	"""Iterate selected meshes with mode switching boilerplate.

	process_fn(obj, mesh, vc, is_edit) is called for each mesh.
	"""
	for obj in bpy.context.selected_objects:
		if obj.type != "MESH":
			continue

		was_edit = context.mode == 'EDIT_MESH'
		if was_edit:
			bpy.ops.object.mode_set(mode='OBJECT')
			bpy.context.view_layer.objects.active = obj
		else:
			bpy.context.view_layer.objects.active = obj
			current_mode = bpy.context.object.mode
			bpy.ops.object.mode_set(mode='OBJECT')

		mesh = obj.data
		vc = _ensure_colors(mesh, create=create_colors)

		if vc is not None:
			process_fn(obj, mesh, vc, was_edit)

		mesh.update()

		if was_edit:
			bpy.ops.object.mode_set(mode='EDIT')
		else:
			bpy.ops.object.mode_set(mode=current_mode)


def _bake_hsl_if_live(context):
	"""If live update is active with non-zero sliders, bake current preview into mesh.

	Call this at the START of every operator to ensure the mesh reflects
	what the user sees before the operator modifies it.
	"""
	if not context.scene.hsl_live_update:
		return
	if (context.scene.hsl_hue == 0
			and context.scene.hsl_saturation == 0
			and context.scene.hsl_lightness == 0):
		return
	# The mesh already has the HSL-shifted colors from live preview.
	# Just reset sliders and clear the snapshot so the mesh state is the truth.
	_hsl_reset_sliders(context)
	_hsl_original_colors.clear()


def _finish_operator(context):
	"""Common operator finish: re-snapshot colors if live update is on."""
	if context.scene.hsl_live_update:
		_hsl_snapshot_colors()


# == HSL LIVE UPDATE

_hsl_original_colors = {}
_hsl_skip_update = [False]


def _hsl_snapshot_colors():
	"""Store original vertex colors for all selected mesh objects."""
	_hsl_original_colors.clear()
	for obj in bpy.context.selected_objects:
		if obj.type == "MESH" and obj.data.color_attributes and len(obj.data.color_attributes) > 0:
			vc = obj.data.color_attributes.active_color
			_hsl_original_colors[obj.name] = _store_colors(vc)


def _hsl_reset_sliders(context):
	"""Reset HSL sliders to neutral without triggering live update."""
	_hsl_skip_update[0] = True
	context.scene.hsl_hue = 0
	context.scene.hsl_saturation = 0
	context.scene.hsl_lightness = 0
	_hsl_skip_update[0] = False


def _hsl_apply_live(context):
	"""Apply HSL adjustment from original colors."""
	if not _hsl_original_colors:
		return
	hue_shift = context.scene.hsl_hue / 360.0
	sat_shift = context.scene.hsl_saturation / 100.0
	lit_shift = context.scene.hsl_lightness / 100.0

	was_edit = context.mode == 'EDIT_MESH'
	if was_edit:
		bpy.ops.object.mode_set(mode='OBJECT')

	for obj_name, colors in _hsl_original_colors.items():
		obj = bpy.data.objects.get(obj_name)
		if not obj or obj.type != "MESH":
			continue
		mesh = obj.data
		vc = mesh.color_attributes.active_color
		for i, (r, g, b, a) in enumerate(colors):
			if i < len(vc.data):
				h, lit, s = colorsys.rgb_to_hls(r, g, b)
				h = (h + hue_shift) % 1.0
				s = _clamp(s + sat_shift)
				lit = _clamp(lit + lit_shift)
				nr, ng, nb = colorsys.hls_to_rgb(h, lit, s)
				vc.data[i].color = [_clamp(nr), _clamp(ng), _clamp(nb), _clamp(a)]
		mesh.update()

	if was_edit:
		bpy.ops.object.mode_set(mode='EDIT')

	for area in context.screen.areas:
		if area.type == 'VIEW_3D':
			area.tag_redraw()


def _hsl_live_toggle(self, context):
	if context.scene.hsl_live_update:
		was_edit = context.mode == 'EDIT_MESH'
		if was_edit:
			bpy.ops.object.mode_set(mode='OBJECT')
		_hsl_snapshot_colors()
		if was_edit:
			bpy.ops.object.mode_set(mode='EDIT')
	else:
		_hsl_original_colors.clear()


def _hsl_slider_update(self, context):
	if _hsl_skip_update[0]:
		return
	if context.scene.hsl_live_update:
		_hsl_apply_live(context)


PROPS5 = [
	('hsl_hue', bpy.props.FloatProperty(name='H', default=0, min=-180, max=180, soft_min=-180, soft_max=180, update=_hsl_slider_update)),
	('hsl_saturation', bpy.props.FloatProperty(name='S', default=0, min=-100, max=100, soft_min=-100, soft_max=100, subtype='PERCENTAGE', update=_hsl_slider_update)),
	('hsl_lightness', bpy.props.FloatProperty(name='L', default=0, min=-100, max=100, soft_min=-100, soft_max=100, subtype='PERCENTAGE', update=_hsl_slider_update)),
	('hsl_live_update', bpy.props.BoolProperty(name='Live Update', default=False, update=_hsl_live_toggle)),
]


# == OPERATORS

class RandomizeVertexColorsSoft(bpy.types.Operator):
	bl_idname = 'opr.randomize_vertex_colors_soft'
	bl_label = 'Randomize Vertex Colors Soft'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Randomize vertex colors per vertex"

	def execute(self, context):
		_bake_hsl_if_live(context)
		intensity = context.scene.randomness_intensity
		rR, rG, rB, rA = context.scene.replaceR, context.scene.replaceG, context.scene.replaceB, context.scene.replaceA

		def process(obj, mesh, vc, is_edit):
			old_colors = _store_colors(vc)

			if vc.domain == 'CORNER':
				vertex_map = _build_vertex_map(mesh)
				for vert_index, loop_indexes in vertex_map.items():
					if is_edit and not mesh.vertices[vert_index].select:
						continue
					# Average color across loops for this vertex
					avg = [0.0, 0.0, 0.0, 0.0]
					for li in loop_indexes:
						for ch in range(4):
							avg[ch] += vc.data[li].color[ch]
					n = len(loop_indexes)
					avg = [v / n for v in avg]

					new_color = _randomize_hsv(avg[0], avg[1], avg[2], avg[3], intensity)
					for li in loop_indexes:
						old = [vc.data[li].color[ch] for ch in range(4)]
						vc.data[li].color = list(new_color)
						if not rR:
							vc.data[li].color[0] = old[0]
						if not rG:
							vc.data[li].color[1] = old[1]
						if not rB:
							vc.data[li].color[2] = old[2]
						if not rA:
							vc.data[li].color[3] = old[3]

			elif vc.domain == 'POINT':
				for i, vert_data in enumerate(vc.data):
					if is_edit and not mesh.vertices[i].select:
						continue
					c = vert_data.color
					new_color = _randomize_hsv(c[0], c[1], c[2], c[3], intensity)
					vert_data.color = list(new_color)

				if not is_edit:
					_apply_channel_mask(vc, old_colors, rR, rG, rB, rA)

		_for_each_mesh(context, process)
		_finish_operator(context)
		return {'FINISHED'}


class RandomizeVertexColorsHard(bpy.types.Operator):
	bl_idname = 'opr.randomize_vertex_colors_hard'
	bl_label = 'Randomize Vertex Colors Hard'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Randomize colors per face corner"

	def execute(self, context):
		_bake_hsl_if_live(context)
		intensity = context.scene.randomness_intensity
		rR, rG, rB, rA = context.scene.replaceR, context.scene.replaceG, context.scene.replaceB, context.scene.replaceA

		def process(obj, mesh, vc, is_edit):
			if vc.domain != 'CORNER':
				self.report({"ERROR"}, "One or more selected object uses per-vertex colors. Convert to face corner and try again.")
				return

			polys = _get_selected_polys(mesh) if is_edit else mesh.polygons
			for poly in polys:
				for li in poly.loop_indices:
					c = vc.data[li].color
					old = [c[0], c[1], c[2], c[3]]
					new_color = _randomize_hsv(c[0], c[1], c[2], c[3], intensity)
					vc.data[li].color = list(new_color)
					if not rR:
						vc.data[li].color[0] = old[0]
					if not rG:
						vc.data[li].color[1] = old[1]
					if not rB:
						vc.data[li].color[2] = old[2]
					if not rA:
						vc.data[li].color[3] = old[3]

		_for_each_mesh(context, process)
		_finish_operator(context)
		return {'FINISHED'}


class HardenVertexColors(bpy.types.Operator):
	bl_idname = 'opr.harden_vertex_colors'
	bl_label = 'Harden Vertex Colors'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Average vertex colors per face"

	def execute(self, context):
		_bake_hsl_if_live(context)

		def process(obj, mesh, vc, is_edit):
			if vc.domain != 'CORNER':
				self.report({"ERROR"}, "One or more selected object uses per-vertex colors. Convert to face corner and try again.")
				return

			polys = _get_selected_polys(mesh) if is_edit else mesh.polygons
			for poly in polys:
				avg = _average_poly_color(vc, poly)
				for li in poly.loop_indices:
					vc.data[li].color = avg

		_for_each_mesh(context, process)
		_finish_operator(context)
		return {'FINISHED'}


class StylizeVertexColors(bpy.types.Operator):
	bl_idname = 'opr.stylize_vertex_colors'
	bl_label = 'Stylize Vertex Colors'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Average vertex colors AND add random color variation"

	def execute(self, context):
		_bake_hsl_if_live(context)
		intensity = context.scene.randomness_intensity2
		rR, rG, rB, rA = context.scene.replaceR2, context.scene.replaceG2, context.scene.replaceB2, context.scene.replaceA2

		def process(obj, mesh, vc, is_edit):
			if vc.domain != 'CORNER':
				self.report({"ERROR"}, "One or more selected object uses per-vertex colors. Convert to face corner and try again.")
				return

			old_colors = _store_colors(vc)
			polys = _get_selected_polys(mesh) if is_edit else mesh.polygons

			for poly in polys:
				avg = _average_poly_color(vc, poly)
				h, s, v = colorsys.rgb_to_hsv(avg[0], avg[1], avg[2])
				new_h = h + (random() - .5) * (intensity / 1.6)
				new_s = s + (random() - .5) * (intensity / 3.0)
				new_v = v + (random() - .5) * (intensity / 5.0)
				new_a = avg[3] + (random() - .5) * (intensity / 5.0)
				nr, ng, nb = colorsys.hsv_to_rgb(new_h, new_s, new_v)

				if is_edit:
					for li in poly.loop_indices:
						old = [vc.data[li].color[ch] for ch in range(4)]
						vc.data[li].color = [nr, ng, nb, new_a]
						if not rR:
							vc.data[li].color[0] = old[0]
						if not rG:
							vc.data[li].color[1] = old[1]
						if not rB:
							vc.data[li].color[2] = old[2]
						if not rA:
							vc.data[li].color[3] = old[3]
				else:
					for li in poly.loop_indices:
						vc.data[li].color = [nr, ng, nb, new_a]

			if not is_edit:
				_apply_channel_mask(vc, old_colors, rR, rG, rB, rA)

		_for_each_mesh(context, process)
		_finish_operator(context)
		return {'FINISHED'}


class InvertVertexColors(bpy.types.Operator):
	bl_idname = 'opr.invert_vertex_colors'
	bl_label = 'Invert Vertex Colors'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Invert vertex colors"

	def execute(self, context):
		_bake_hsl_if_live(context)
		rR, rG, rB, rA = context.scene.replaceR3, context.scene.replaceG3, context.scene.replaceB3, context.scene.replaceA3

		def process(obj, mesh, vc, is_edit):
			if is_edit:
				if vc.domain == 'CORNER':
					vertex_map = _build_vertex_map(mesh)
					selected = {v.index for v in _get_selected_verts(mesh)}
					for vert_index, loop_indexes in vertex_map.items():
						if vert_index not in selected:
							continue
						for li in loop_indexes:
							if rR:
								vc.data[li].color[0] = 1 - vc.data[li].color[0]
							if rG:
								vc.data[li].color[1] = 1 - vc.data[li].color[1]
							if rB:
								vc.data[li].color[2] = 1 - vc.data[li].color[2]
							if rA:
								vc.data[li].color[3] = 1 - vc.data[li].color[3]
				elif vc.domain == 'POINT':
					for vert in _get_selected_verts(mesh):
						c = vc.data[vert.index].color
						if rR:
							c[0] = 1 - c[0]
						if rG:
							c[1] = 1 - c[1]
						if rB:
							c[2] = 1 - c[2]
						if rA:
							c[3] = 1 - c[3]
			else:
				for vert_data in vc.data:
					c = vert_data.color
					if rR:
						c[0] = 1 - c[0]
					if rG:
						c[1] = 1 - c[1]
					if rB:
						c[2] = 1 - c[2]
					if rA:
						c[3] = 1 - c[3]

		_for_each_mesh(context, process, create_colors=False)
		_finish_operator(context)
		return {'FINISHED'}


class BlendVertexColorsSoft(bpy.types.Operator):
	bl_idname = 'opr.blend_vertex_colors_soft'
	bl_label = 'Blend Vertex Colors (by vertex)'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Blend vertex colors"

	def execute(self, context):
		_bake_hsl_if_live(context)
		tint = context.scene.tint_color
		mode = context.scene.tint_mode

		def process(obj, mesh, vc, is_edit):
			if is_edit:
				if vc.domain == 'CORNER':
					vertex_map = _build_vertex_map(mesh)
					selected = {v.index for v in _get_selected_verts(mesh)}
					for vert_index, loop_indexes in vertex_map.items():
						if vert_index not in selected:
							continue
						for li in loop_indexes:
							_blend_color_rgb(vc.data[li].color, tint, mode)
				elif vc.domain == 'POINT':
					for vert in _get_selected_verts(mesh):
						_blend_color_rgb(vc.data[vert.index].color, tint, mode)
			else:
				for vert_data in vc.data:
					_blend_color_rgb(vert_data.color, tint, mode)

		_for_each_mesh(context, process, create_colors=False)
		_finish_operator(context)
		return {'FINISHED'}


class BlendVertexColors(bpy.types.Operator):
	bl_idname = 'opr.blend_vertex_colors'
	bl_label = 'Blend Vertex Colors (by face)'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Blend vertex colors"

	def execute(self, context):
		_bake_hsl_if_live(context)
		tint = context.scene.tint_color
		mode = context.scene.tint_mode

		def process(obj, mesh, vc, is_edit):
			if vc.domain == 'POINT':
				self.report({"ERROR"}, "One or more selected object uses per-vertex colors. Convert to face corner and try again.")
				return

			if is_edit:
				polys = _get_selected_polys(mesh)
				for poly in polys:
					for li in poly.loop_indices:
						_blend_color_rgb(vc.data[li].color, tint, mode)
			else:
				for vert_data in vc.data:
					_blend_color_rgb(vert_data.color, tint, mode)

		_for_each_mesh(context, process, create_colors=False)
		_finish_operator(context)
		return {'FINISHED'}


class AdjustHSL(bpy.types.Operator):
	bl_idname = 'opr.apply_hsl'
	bl_label = 'Apply HSL'
	bl_options = {'REGISTER', "UNDO"}

	@classmethod
	def description(cls, context, properties):
		return "Adjust Hue, Saturation and Lightness of vertex colors"

	def execute(self, context):
		if context.scene.hsl_live_update:
			# Live preview already applied the HSL shift to the mesh.
			# Just bake it: reset sliders and re-snapshot from current mesh state.
			_hsl_reset_sliders(context)
			_hsl_original_colors.clear()
			_hsl_snapshot_colors()
			return {'FINISHED'}

		# Non-live mode: apply HSL shift manually
		hue_shift = context.scene.hsl_hue / 360.0
		sat_shift = context.scene.hsl_saturation / 100.0
		lit_shift = context.scene.hsl_lightness / 100.0

		def _apply_hsl(color):
			r, g, b, a = color[0], color[1], color[2], color[3]
			h, lit, s = colorsys.rgb_to_hls(r, g, b)
			h = (h + hue_shift) % 1.0
			s = _clamp(s + sat_shift)
			lit = _clamp(lit + lit_shift)
			nr, ng, nb = colorsys.hls_to_rgb(h, lit, s)
			return [_clamp(nr), _clamp(ng), _clamp(nb), _clamp(a)]

		def process(obj, mesh, vc, is_edit):
			if is_edit:
				if vc.domain == 'CORNER':
					vertex_map = _build_vertex_map(mesh)
					selected = {v.index for v in _get_selected_verts(mesh)}
					for vert_index, loop_indexes in vertex_map.items():
						if vert_index not in selected:
							continue
						for li in loop_indexes:
							vc.data[li].color = _apply_hsl(vc.data[li].color)
				elif vc.domain == 'POINT':
					for vert in _get_selected_verts(mesh):
						vc.data[vert.index].color = _apply_hsl(vc.data[vert.index].color)
			else:
				for vert_data in vc.data:
					vert_data.color = _apply_hsl(vert_data.color)

		_for_each_mesh(context, process, create_colors=False)
		_hsl_reset_sliders(context)
		return {'FINISHED'}


# == PANELS

class VertexColorStylizerPanel(bpy.types.Panel):
	bl_idname = 'VIEW3D_PT_vertex_color_stylizer'
	bl_label = 'Vertex Color Stylizer'
	bl_space_type = 'VIEW_3D'
	bl_region_type = 'UI'
	bl_category = "Vert Color Stylizer"

	def draw(self, context):
		layout = self.layout

		vis_box = layout.box()
		vis_box2 = layout.box()
		vis_box3 = layout.box()
		vis_box4 = layout.box()
		vis_box5 = layout.box()

		vis_box.operator('opr.randomize_vertex_colors_soft', text='Randomize Vertex Colors (soft)')
		vis_box.operator('opr.randomize_vertex_colors_hard', text='Randomize Vertex Colors (hard)')

		row = vis_box.row()
		row.prop(context.scene, 'replaceR')
		row.prop(context.scene, 'replaceG')
		row.prop(context.scene, 'replaceB')
		row.prop(context.scene, 'replaceA')
		row = vis_box.row()
		row.prop(context.scene, 'randomness_intensity')
		vis_box.label(text='adds noise to vert color')

		vis_box2.operator('opr.harden_vertex_colors', text='Harden Vertex Colors')
		vis_box2.label(text='averages vert colors per face')

		vis_box3.operator('opr.stylize_vertex_colors', text='Stylize Vertex Colors')
		row = vis_box3.row()
		row.prop(context.scene, 'replaceR2')
		row.prop(context.scene, 'replaceG2')
		row.prop(context.scene, 'replaceB2')
		row.prop(context.scene, 'replaceA2')
		row = vis_box3.row()
		row.prop(context.scene, 'randomness_intensity2')
		vis_box3.label(text='averages vert colors AND adds noise')

		vis_box4.operator('opr.invert_vertex_colors', text='Invert Vertex Colors')
		row = vis_box4.row()
		row.prop(context.scene, 'replaceR3')
		row.prop(context.scene, 'replaceG3')
		row.prop(context.scene, 'replaceB3')
		row.prop(context.scene, 'replaceA3')

		vis_box5.operator('opr.blend_vertex_colors', text='Blend Vertex Colors (by face)')
		vis_box5.operator('opr.blend_vertex_colors_soft', text='Blend Vertex Colors (by vertex)')
		row = vis_box5.row()
		row.prop(context.scene, 'tint_color')
		row.prop(context.scene, 'tint_mode')

		vis_box6 = layout.box()
		row = vis_box6.row()
		row.operator('opr.apply_hsl', text='Apply HSL')
		row.prop(context.scene, 'hsl_live_update', toggle=True)
		row = vis_box6.row()
		row.prop(context.scene, 'hsl_hue')
		row = vis_box6.row()
		row.prop(context.scene, 'hsl_saturation')
		row = vis_box6.row()
		row.prop(context.scene, 'hsl_lightness')
		vis_box6.label(text='shift hue, saturation & lightness')

		layout.label(text='Pixelbutterfly Tools')


class PanelPreferences(bpy.types.AddonPreferences):
	bl_idname = __name__

	def draw(self, context):
		layout = self.layout
		box = layout.box()
		box.label(text="Additional Links")
		col = box.column(align=True)
		col.operator("wm.url_open", text="Developer Website", icon='WORDWRAP_ON').url = "https://www.pixelbutterfly.com"


# == MAIN ROUTINE

CLASSES = [
	RandomizeVertexColorsSoft,
	RandomizeVertexColorsHard,
	HardenVertexColors,
	StylizeVertexColors,
	InvertVertexColors,
	BlendVertexColors,
	BlendVertexColorsSoft,
	AdjustHSL,
	VertexColorStylizerPanel,
	PanelPreferences
]

ALL_PROPS = [PROPS, PROPS2, PROPS3, PROPS4, PROPS5]


def register():
	for prop_group in ALL_PROPS:
		for prop_name, prop_value in prop_group:
			setattr(bpy.types.Scene, prop_name, prop_value)
	for klass in CLASSES:
		bpy.utils.register_class(klass)


def unregister():
	for prop_group in ALL_PROPS:
		for prop_name, _ in prop_group:
			delattr(bpy.types.Scene, prop_name)
	for klass in CLASSES:
		bpy.utils.unregister_class(klass)


if __name__ == '__main__':
	register()
