#!/usr/bin/env python3
"""AT-SPI dump of the running application, in a fresh process so nothing is cached.
dump.py tree <out.json>      every showing node
dump.py press <index>        call the first action of node <index> of the tree
"""
import json, sys
import pyatspi

def application():
    desktop = pyatspi.Registry.getDesktop(0)
    for app in desktop:
        if app and 'neroshop' in (app.name or '').lower():
            return app
    sys.exit('application not on the AT-SPI bus: %s' % [a.name for a in desktop if a])

def walk(node, depth, out):
    states = node.getState()
    showing = states.contains(pyatspi.STATE_SHOWING) and states.contains(pyatspi.STATE_VISIBLE)
    if depth > 1 and not showing:
        return
    try:
        action = node.queryAction()
        actions = [action.getName(i) for i in range(action.nActions)]
    except NotImplementedError:
        actions = []
    try:
        e = node.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
        box = [e.x, e.y, e.width, e.height]
    except NotImplementedError:
        box = None
    names = [n for n, s in (('focusable', pyatspi.STATE_FOCUSABLE), ('focused', pyatspi.STATE_FOCUSED),
             ('checked', pyatspi.STATE_CHECKED), ('enabled', pyatspi.STATE_ENABLED), ('editable', pyatspi.STATE_EDITABLE)) if states.contains(s)]
    try:
        t = node.queryText()
        content = t.getText(0, t.characterCount)[:200]
    except NotImplementedError:
        content = None
    out.append((node, dict(text=content, depth=depth, role=node.getRoleName(), name=node.name, desc=node.description,
                           states=names, actions=actions, box=box)))
    for i in range(min(node.childCount, 500)):
        child = node.getChildAtIndex(i)
        if child is not None and depth < 40:
            walk(child, depth + 1, out)

out = []
walk(application(), 0, out)
if sys.argv[1] == 'tree':
    json.dump([d for _, d in out], open(sys.argv[2], 'w'))
else:
    action = out[int(sys.argv[2])][0].queryAction()
    action.doAction(next(i for i in range(action.nActions) if action.getName(i) == sys.argv[3]))
