"""
CADlighten - automatic lightening pockets for flat plates in Autodesk Fusion.

Select a planar face, pick a pattern (triangle, hex, square/diamond or your own sketch
ribs) and CADlighten cuts pockets that keep a margin around the plate edge, a boss around
every hole and filleted corners sized for your router bit.
"""

import adsk.core
import adsk.fusion
import math
import os
import traceback

try:
    from . import pocket_core as pc
except ImportError:          # loaded as a plain script
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import pocket_core as pc

CMD_ID = 'SriTechLab_CADlighten'
CMD_NAME = 'Pocket'
CMD_TOOLTIP = ('CADlighten: lighten a flat plate with triangle, hex or square pockets, or pockets '
               'between your own sketch ribs. Keeps margins around edges and holes.')
PANEL_ID = 'SolidModifyPanel'
RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', 'CADlighten')

PATTERNS = [('Triangle', 'triangle'), ('Hexagon', 'hex'), ('Square / Diamond', 'square'),
            ('Sketch ribs only', 'none')]

DEFAULTS_IN = {'pitch': '1.5 in', 'rib': '0.125 in', 'edge': '0.25 in', 'hole': '0.15 in',
               'fillet': '0.0625 in', 'min_size': '0.25 in', 'depth': '0.0625 in',
               'shift_x': '0 in', 'shift_y': '0 in'}
DEFAULTS_MM = {'pitch': '40 mm', 'rib': '3 mm', 'edge': '6 mm', 'hole': '4 mm',
               'fillet': '1.6 mm', 'min_size': '6 mm', 'depth': '1.5 mm',
               'shift_x': '0 mm', 'shift_y': '0 mm'}
LENGTH_KEYS = ['pitch', 'rib', 'edge', 'hole', 'fillet', 'min_size', 'depth', 'shift_x', 'shift_y']

app = None
ui = None
_handlers = []
_last = {}          # settings remembered between runs of the command (this session)


# ============================================================== add-in entry points

def run(context):
    global app, ui
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        cmd_def = ui.commandDefinitions.itemById(CMD_ID)
        if cmd_def:
            cmd_def.deleteMe()
        cmd_def = ui.commandDefinitions.addButtonDefinition(CMD_ID, CMD_NAME, CMD_TOOLTIP, RESOURCES)
        on_created = CommandCreatedHandler()
        cmd_def.commandCreated.add(on_created)
        _handlers.append(on_created)
        panel = ui.allToolbarPanels.itemById(PANEL_ID)
        if panel:
            old = panel.controls.itemById(CMD_ID)
            if old:
                old.deleteMe()
            panel.controls.addCommand(cmd_def)
    except Exception:
        if ui:
            ui.messageBox('CADlighten failed to start:\n{}'.format(traceback.format_exc()))


def stop(context):
    try:
        panel = ui.allToolbarPanels.itemById(PANEL_ID)
        if panel:
            ctrl = panel.controls.itemById(CMD_ID)
            if ctrl:
                ctrl.deleteMe()
        cmd_def = ui.commandDefinitions.itemById(CMD_ID)
        if cmd_def:
            cmd_def.deleteMe()
        del _handlers[:]
    except Exception:
        if ui:
            ui.messageBox('CADlighten failed to stop:\n{}'.format(traceback.format_exc()))


# ============================================================== command dialog

class CommandCreatedHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            cmd = args.command
            design = adsk.fusion.Design.cast(app.activeProduct)
            if not design:
                ui.messageBox('Pocket works in the Design workspace.')
                return
            units = design.unitsManager.defaultLengthUnits
            defaults = DEFAULTS_IN if units in ('in', 'ft') else DEFAULTS_MM

            def value(key):
                if key in _last:
                    return adsk.core.ValueInput.createByReal(_last[key])
                return adsk.core.ValueInput.createByString(defaults[key])

            inputs = cmd.commandInputs
            face_in = inputs.addSelectionInput('face', 'Face', 'Select the flat face to pocket')
            face_in.addSelectionFilter('PlanarFaces')
            face_in.setSelectionLimits(1, 1)

            pattern_in = inputs.addDropDownCommandInput(
                'pattern', 'Pattern', adsk.core.DropDownStyles.TextListDropDownStyle)
            current = _last.get('pattern', 'triangle')
            for label, key in PATTERNS:
                pattern_in.listItems.add(label, key == current, '')

            pitch_in = inputs.addValueInput('pitch', 'Cell size', units, value('pitch'))
            pitch_in.tooltip = 'Triangle side / hexagon centre spacing / square size'
            pitch_in.isVisible = current != 'none'
            inputs.addValueInput('rib', 'Rib width', units, value('rib'))
            edge_in = inputs.addValueInput('edge', 'Edge margin', units, value('edge'))
            edge_in.tooltip = 'Solid border kept along the outside edge and around non-round cut-outs'
            hole_in = inputs.addValueInput('hole', 'Hole margin', units, value('hole'))
            hole_in.tooltip = 'Solid ring kept around every round hole'
            fillet_in = inputs.addValueInput('fillet', 'Corner radius', units, value('fillet'))
            fillet_in.tooltip = 'Pocket corner radius. Use at least your cutter radius; 0 for sharp corners'

            ribs_in = inputs.addSelectionInput('ribs', 'Sketch ribs',
                                               'Optional: sketch lines to use as rib centrelines')
            ribs_in.addSelectionFilter('SketchLines')
            ribs_in.setSelectionLimits(0, 0)
            ribs_in.tooltip = ('Optional. Each selected sketch line becomes a rib, '
                               'like Onshape Lighten. Works with any pattern.')

            adv = inputs.addGroupCommandInput('advanced', 'Advanced')
            adv.isExpanded = False
            a = adv.children
            ang = _last.get('angle')
            a.addValueInput('angle', 'Pattern angle', 'deg',
                            adsk.core.ValueInput.createByReal(ang) if ang is not None
                            else adsk.core.ValueInput.createByString('0 deg'))
            a.addValueInput('shift_x', 'Pattern shift X', units, value('shift_x'))
            a.addValueInput('shift_y', 'Pattern shift Y', units, value('shift_y'))
            min_in = a.addValueInput('min_size', 'Min pocket size', units, value('min_size'))
            min_in.tooltip = 'Pockets narrower than this are left solid'
            through = _last.get('through', True)
            a.addBoolValueInput('through', 'Cut through', True, '', through)
            depth_in = a.addValueInput('depth', 'Pocket depth', units, value('depth'))
            depth_in.isVisible = not through

            inputs.addBoolValueInput('preview', 'Preview', True, '', _last.get('preview', False))

            on_exec = ExecuteHandler()
            cmd.execute.add(on_exec)
            _handlers.append(on_exec)
            on_preview = PreviewHandler()
            cmd.executePreview.add(on_preview)
            _handlers.append(on_preview)
            on_changed = InputChangedHandler()
            cmd.inputChanged.add(on_changed)
            _handlers.append(on_changed)
            on_validate = ValidateHandler()
            cmd.validateInputs.add(on_validate)
            _handlers.append(on_validate)
        except Exception:
            ui.messageBox('CADlighten error:\n{}'.format(traceback.format_exc()))


class InputChangedHandler(adsk.core.InputChangedEventHandler):
    def notify(self, args):
        try:
            changed = args.input
            inputs = args.inputs
            if changed.id == 'through':
                inputs.itemById('depth').isVisible = not changed.value
            elif changed.id == 'pattern':
                key = _pattern_key(changed)
                inputs.itemById('pitch').isVisible = key != 'none'
        except Exception:
            pass


class ValidateHandler(adsk.core.ValidateInputsEventHandler):
    def notify(self, args):
        try:
            inputs = args.inputs
            ok = inputs.itemById('face').selectionCount == 1
            rib = inputs.itemById('rib').value
            pitch = inputs.itemById('pitch').value
            key = _pattern_key(inputs.itemById('pattern'))
            ok = ok and rib > 0
            ok = ok and inputs.itemById('edge').value >= 0 and inputs.itemById('hole').value >= 0
            ok = ok and inputs.itemById('fillet').value >= 0
            if key != 'none':
                ok = ok and pitch > 2 * rib
            else:
                ok = ok and inputs.itemById('ribs').selectionCount > 0
            if not inputs.itemById('through').value:
                ok = ok and inputs.itemById('depth').value > 0
            args.areInputsValid = ok
        except Exception:
            args.areInputsValid = False


class PreviewHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            inputs = args.command.commandInputs
            if not inputs.itemById('preview').value:
                return
            params = _read_params(inputs)
            _remember(params)
            result = pocket_face(params)
            if result.get('ok'):
                args.isValidResult = True
        except Exception:
            pass        # a failed preview just shows nothing; OK will report the error


class ExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            params = _read_params(args.command.commandInputs)
            _remember(params)
            result = pocket_face(params)
            ui.messageBox(result['message'], CMD_NAME)
        except Exception:
            ui.messageBox('CADlighten failed:\n{}'.format(traceback.format_exc()), CMD_NAME)


def _pattern_key(dropdown):
    item = dropdown.selectedItem
    label = item.name if item else 'Triangle'
    for lab, key in PATTERNS:
        if lab == label:
            return key
    return 'triangle'


def _read_params(inputs):
    p = {}
    for key in LENGTH_KEYS:
        p[key] = inputs.itemById(key).value
    p['angle'] = inputs.itemById('angle').value
    p['through'] = inputs.itemById('through').value
    p['preview'] = inputs.itemById('preview').value
    p['pattern'] = _pattern_key(inputs.itemById('pattern'))
    p['face'] = inputs.itemById('face').selection(0).entity
    ribs_in = inputs.itemById('ribs')
    p['ribs'] = [ribs_in.selection(i).entity for i in range(ribs_in.selectionCount)]
    return p


def _remember(p):
    for key in LENGTH_KEYS + ['angle', 'through', 'preview', 'pattern']:
        _last[key] = p[key]


# ============================================================== the work

def pocket_face(p):
    """Build the pocket sketch, cut it and fillet the corners. Returns a result dict."""
    design = adsk.fusion.Design.cast(app.activeProduct)
    face = adsk.fusion.BRepFace.cast(p['face'])
    occ = face.assemblyContext
    nface = face.nativeObject if occ else face
    body = nface.body
    comp = body.parentComponent
    world_to_comp = None
    if occ:
        world_to_comp = occ.transform2.copy()
        world_to_comp.invert()

    try:
        mass_before = body.physicalProperties.mass
    except Exception:
        mass_before = None

    sketch = comp.sketches.add(nface)
    sketch.name = 'CADlighten'
    _clear_sketch(sketch)
    sketch.isComputeDeferred = True

    outer, holes = _face_loops(nface, sketch)
    origin = pc.poly_centroid(outer.oriented().polygon())
    origin = (origin[0] + p['shift_x'] + 3.7e-5, origin[1] + p['shift_y'] + 2.9e-5)
    patterns = [pc.make_pattern(p['pattern'], origin, p['angle'], p['pitch'])]
    segs = _rib_segments(p['ribs'], sketch, world_to_comp)
    if segs:
        patterns.append(pc.SegmentRibs(segs))

    spec = pc.PocketSpec(outer, holes, p['edge'], p['hole'], p['rib'], patterns)
    prims = spec.primitives()
    draw_failures = _draw(sketch, prims)
    sketch.isComputeDeferred = False

    profiles, stats, area = _pick_profiles(sketch, spec, p['min_size'], p['fillet'])
    if profiles.count == 0:
        sketch.deleteMe()
        msg = ('No pockets fit on this face with these settings.\n\n'
               'Try a smaller rib width or margins, a larger cell size, or a smaller '
               'min pocket size.')
        if stats.get('island'):
            msg += ('\n\n{} region(s) were skipped because a hole boss would be left '
                    'floating. Add a sketch rib through those holes.'.format(stats['island']))
        return {'ok': False, 'message': msg}

    ext = _cut(comp, sketch, nface, body, profiles, p)
    fillet_note = ''
    fillet_feats = []
    if p['fillet'] > 1e-6:
        fillet_feats, sharp_groups = _fillet(comp, ext, sketch, p['fillet'])
        if sharp_groups:
            fillet_note = '\n{} pocket(s) could not be filleted and were left sharp.'.format(sharp_groups)

    saved = ''
    try:
        if mass_before is not None:
            mass_after = body.physicalProperties.mass
            dm = mass_before - mass_after
            if dm > 0:
                saved = '{:.0f} g ({:.2f} lb) removed'.format(dm * 1000.0, dm * 2.20462)
    except Exception:
        pass

    _group_timeline(design, sketch, [ext] + fillet_feats, profiles.count, saved)

    lines = ['{} pockets cut.'.format(profiles.count)]
    if saved:
        lines.append(saved + '.')
    if stats.get('island'):
        lines.append('{} region(s) left solid so a hole boss would not float '
                     '(add a sketch rib to connect it).'.format(stats['island']))
    if stats.get('small'):
        lines.append('{} region(s) were smaller than the min pocket size.'.format(stats['small']))
    if draw_failures:
        lines.append('{} sketch curve(s) could not be drawn.'.format(draw_failures))
    return {'ok': True, 'message': '\n'.join(lines) + fillet_note, 'area': area}


def _clear_sketch(sketch):
    """Remove face edges Fusion may auto-project; they would only add extra profiles."""
    try:
        curves = [sketch.sketchCurves.item(i) for i in range(sketch.sketchCurves.count)]
        for c in curves:
            if c.isValid:
                c.deleteMe()
    except Exception:
        pass


def _p2(sketch, pt, world_to_comp=None):
    pt = pt.copy()
    if world_to_comp is not None:
        pt.transformBy(world_to_comp)
    q = sketch.modelToSketchSpace(pt)
    return (q.x, q.y)


def _face_loops(face, sketch):
    outer = None
    holes = []
    for loop in face.loops:
        els = []
        for coedge in loop.coEdges:
            els.extend(_edge_elements(coedge, sketch))
        circles = [e for e in els if e.kind == 'circle']
        if circles:
            lp = pc.Loop([circles[0]], loop.isOuter)
        else:
            lp = pc.Loop(pc.order_elements(els), loop.isOuter)
        if loop.isOuter:
            outer = lp
        else:
            holes.append(lp)
    return outer, holes


def _edge_elements(coedge, sketch):
    edge = coedge.edge
    geom = edge.geometry
    ev = edge.evaluator
    ok, t0, t1 = ev.getParameterExtents()
    gtype = geom.objectType
    if gtype == adsk.core.Circle3D.classType():
        c = adsk.core.Circle3D.cast(geom)
        return [pc.Circle(_p2(sketch, c.center), c.radius)]
    if gtype == adsk.core.Line3D.classType():
        els = [pc.Line(_p2(sketch, edge.startVertex.geometry), _p2(sketch, edge.endVertex.geometry))]
    elif gtype == adsk.core.Arc3D.classType():
        ok, pm = ev.getPointAtParameter((t0 + t1) / 2.0)
        els = [pc.arc_from_3pts(_p2(sketch, edge.startVertex.geometry), _p2(sketch, pm),
                                _p2(sketch, edge.endVertex.geometry))]
    else:
        # splines, ellipses and anything else: fine polyline
        ok, pts = ev.getStrokes(t0, t1, 0.001)
        xy = [_p2(sketch, q) for q in pts]
        if len(xy) < 2:
            return []
        if edge.startVertex is None:        # closed curve such as a full ellipse
            if pc.dist(xy[0], xy[-1]) > 1e-6:
                xy.append(xy[0])
        els = [pc.Line(xy[i], xy[i + 1]) for i in range(len(xy) - 1) if pc.dist(xy[i], xy[i + 1]) > 1e-7]
    if coedge.isOpposedToEdge:
        els = [e.reversed() for e in reversed(els)]
    return els


def _rib_segments(lines, sketch, world_to_comp):
    segs = []
    for ln in lines:
        ln = adsk.fusion.SketchLine.cast(ln)
        if not ln:
            continue
        a = _p2(sketch, ln.startSketchPoint.worldGeometry, world_to_comp)
        b = _p2(sketch, ln.endSketchPoint.worldGeometry, world_to_comp)
        segs.append((a, b))
    return segs


def _draw(sketch, prims):
    """Draw primitives, re-using sketch points where curves meet so profiles close."""
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs
    circles = sketch.sketchCurves.sketchCircles
    grid = {}
    cell = 1e-5

    def key(q):
        return (int(math.floor(q[0] / cell)), int(math.floor(q[1] / cell)))

    def find(q):
        kx, ky = key(q)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for xy, sp in grid.get((kx + dx, ky + dy), ()):
                    if pc.dist(xy, q) < pc.JOIN_TOL and sp.isValid:
                        return sp
        return None

    def point(q):
        sp = find(q)
        return sp if sp else adsk.core.Point3D.create(q[0], q[1], 0)

    def remember(q, sp):
        if find(q) is None:
            grid.setdefault(key(q), []).append((q, sp))

    def remember_ends(curve, a, b):
        for sp in (curve.startSketchPoint, curve.endSketchPoint):
            g = sp.geometry
            xy = (g.x, g.y)
            remember(a if pc.dist(xy, a) < pc.dist(xy, b) else b, sp)

    failures = 0
    for pr in prims:
        try:
            if pr[0] == 'line':
                ln = lines.addByTwoPoints(point(pr[1]), point(pr[2]))
                remember_ends(ln, pr[1], pr[2])
            elif pr[0] == 'arc3':
                arc = None
                try:
                    arc = arcs.addByThreePoints(point(pr[1]), adsk.core.Point3D.create(pr[2][0], pr[2][1], 0),
                                                point(pr[3]))
                except Exception:
                    arc = None
                if arc:
                    remember_ends(arc, pr[1], pr[3])
                else:
                    # very small arcs can fail; a chord keeps the profile closed
                    ln = lines.addByTwoPoints(point(pr[1]), point(pr[3]))
                    remember_ends(ln, pr[1], pr[3])
            elif pr[0] == 'circle':
                circles.addByCenterRadius(adsk.core.Point3D.create(pr[1][0], pr[1][1], 0), pr[2])
        except Exception:
            failures += 1
    return failures


def _pick_profiles(sketch, spec, min_size, fillet_r):
    chosen = adsk.core.ObjectCollection.create()
    stats = {}
    total_area = 0.0
    in_sketch_space = [None]
    for prof in sketch.profiles:
        try:
            ap = prof.areaProperties(adsk.fusion.CalculationAccuracy.LowCalculationAccuracy)
            if pc.quick_reject(ap.area, ap.perimeter, min_size, fillet_r):
                stats['rib'] = stats.get('rib', 0) + 1
                continue
            outer_poly, hole_polys = None, []
            for loop in prof.profileLoops:
                poly = _loop_polygon(loop, sketch, in_sketch_space)
                if loop.isOuter:
                    outer_poly = poly
                else:
                    hole_polys.append(poly)
            if not outer_poly or len(outer_poly) < 3:
                continue
            status, area = pc.evaluate_region(spec, outer_poly, hole_polys, min_size, fillet_r)
            stats[status] = stats.get(status, 0) + 1
            if status == 'pocket':
                chosen.add(prof)
                total_area += area
        except Exception:
            stats['error'] = stats.get('error', 0) + 1
    return chosen, stats, total_area


def _loop_polygon(loop, sketch, in_sketch_space):
    parts = []
    for pcurve in loop.profileCurves:
        geom = pcurve.geometry
        ev = geom.evaluator
        ok, t0, t1 = ev.getParameterExtents()
        ok, pts = ev.getStrokes(t0, t1, 0.0005)
        if in_sketch_space[0] is None:
            in_sketch_space[0] = _geometry_is_sketch_space(pcurve, pts)
        if in_sketch_space[0]:
            parts.append([(q.x, q.y) for q in pts])
        else:
            parts.append([_p2(sketch, q) for q in pts])
    return pc.chain_polylines(parts)


def _geometry_is_sketch_space(pcurve, pts):
    """ProfileCurve.geometry is documented loosely; check it against the sketch-space bbox."""
    try:
        bb = pcurve.boundingBox
        q = pts[len(pts) // 2]
        tol = 1e-4
        return (bb.minPoint.x - tol <= q.x <= bb.maxPoint.x + tol and
                bb.minPoint.y - tol <= q.y <= bb.maxPoint.y + tol and abs(q.z) < tol)
    except Exception:
        return True


def _cut(comp, sketch, face, body, profiles, p):
    extrudes = comp.features.extrudeFeatures
    ext_in = extrudes.createInput(profiles, adsk.fusion.FeatureOperations.CutFeatureOperation)
    ok, face_normal = face.evaluator.getNormalAtPoint(face.pointOnFace)
    sk_normal = sketch.xDirection.crossProduct(sketch.yDirection)
    if sk_normal.dotProduct(face_normal) > 0:
        direction = adsk.fusion.ExtentDirections.NegativeExtentDirection
    else:
        direction = adsk.fusion.ExtentDirections.PositiveExtentDirection
    if p['through']:
        extent = adsk.fusion.ThroughAllExtentDefinition.create()
    else:
        extent = adsk.fusion.DistanceExtentDefinition.create(adsk.core.ValueInput.createByReal(p['depth']))
    ext_in.setOneSideExtent(extent, direction)
    ext_in.participantBodies = [body]
    ext = extrudes.add(ext_in)
    ext.name = 'CADlighten cut'
    return ext


def _fillet(comp, ext, sketch, radius):
    """Fillet the vertical pocket corners. Returns (features, number of groups left sharp)."""
    axis = sketch.xDirection.crossProduct(sketch.yDirection)
    axis.normalize()
    side = {}
    for f in ext.sideFaces:
        side[f.tempId] = f
    parent = dict((k, k) for k in side)

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    corner_edges = {}
    for f in side.values():
        for e in f.edges:
            if e.tempId in corner_edges:
                continue
            faces = [g for g in e.faces]
            if len(faces) != 2 or faces[0].tempId not in side or faces[1].tempId not in side:
                continue
            a, b = root(faces[0].tempId), root(faces[1].tempId)
            if a != b:
                parent[a] = b
            if e.geometry.objectType != adsk.core.Line3D.classType() or e.startVertex is None:
                continue
            v = e.startVertex.geometry.vectorTo(e.endVertex.geometry)
            if v.length < 1e-6:
                continue
            v.normalize()
            if abs(v.dotProduct(axis)) < 0.999:
                continue
            mid = e.startVertex.geometry.copy()
            v2 = e.startVertex.geometry.vectorTo(e.endVertex.geometry)
            v2.scaleBy(0.5)
            mid.translateBy(v2)
            ok0, n0 = faces[0].evaluator.getNormalAtPoint(mid)
            ok1, n1 = faces[1].evaluator.getNormalAtPoint(mid)
            if ok0 and ok1 and n0.angleTo(n1) > math.radians(3):
                corner_edges[e.tempId] = (e, faces[0].tempId)
    if not corner_edges:
        return [], 0

    groups = {}
    for e, fid in corner_edges.values():
        groups.setdefault(root(fid), []).append(e)

    fillets = comp.features.filletFeatures

    def make(edge_lists):
        coll = adsk.core.ObjectCollection.create()
        for edges in edge_lists:
            for e in edges:
                coll.add(e)
        fin = fillets.createInput()
        fin.isRollingBallCorner = True
        rv = adsk.core.ValueInput.createByReal(radius)
        try:
            fin.edgeSetInputs.addConstantRadiusEdgeSet(coll, rv, False)
        except AttributeError:
            fin.addConstantRadiusEdgeSet(coll, rv, False)      # older Fusion builds
        feat = fillets.add(fin)
        feat.name = 'CADlighten fillets'
        return feat

    try:
        return [make(list(groups.values()))], 0
    except Exception:
        pass
    # one pocket is stopping the whole fillet: do them pocket by pocket instead
    feats, failed = [], 0
    for edges in groups.values():
        try:
            if all(e.isValid for e in edges):
                feats.append(make([edges]))
            else:
                failed += 1
        except Exception:
            failed += 1
    return feats, failed


def _group_timeline(design, sketch, feats, count, saved):
    try:
        if design.designType != adsk.fusion.DesignTypes.ParametricDesignType:
            return
        start = sketch.timelineObject.index
        end = max(f.timelineObject.index for f in feats if f)
        group = design.timeline.timelineGroups.add(start, end)
        name = 'CADlighten ({} pockets'.format(count)
        if saved:
            name += ', ' + saved.split(' (')[0]
        group.name = name + ')'
    except Exception:
        pass
