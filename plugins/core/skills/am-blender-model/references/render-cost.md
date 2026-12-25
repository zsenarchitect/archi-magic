# Render cost in Blender

Use this before you render a scene with many copied objects (trees, stones, chairs, cars) in Cycles (issue #684).
Cycles is the render engine of Blender that traces light. A "copy" here is an object that shares its mesh with other objects (Alt+D, or a collection instance).

This skill does not render by itself. These rules are for a render script that you write for the user.

## Test one frame first

1. Render one frame at low samples and at the final size:
   `blender --background scene.blend --python-expr "import bpy; bpy.context.scene.cycles.samples = 8" --render-output //test_ --render-frame 1`
2. Read the peak memory of the Blender process, for example in Task Manager. Read the time stamps in the log.
3. Split the time in two: the time **before** the first sample (preparation), and the sampling time.
4. Calculate the full run: (preparation + sampling at the final samples) x number of frames. Tell the user this time before you start.
5. Stop when the memory is more than the computer has, or when the time is too long. Fix the scene first.

A second frame shows if Blender prepares the scene again for each frame.

## Keep the copies shared

A material that is set on each **object** makes Cycles store the mesh again for each copy. Set it on the shared **mesh** data.

```python
# Wrong: each copy becomes separate data in the render.
for obj in copies:
    obj.material_slots[0].link = 'OBJECT'
    obj.material_slots[0].material = mask

# Right: one change on each shared mesh.
for mesh in {obj.data for obj in copies}:
    mesh.materials[0] = mask
```

Measured with Blender 5.3.1, Cycles on the CPU, 1500 copies of one mesh with 20480 triangles:

| Mask material | Peak memory | Render time |
|---|---|---|
| None | 451 MB | 0.3 s |
| On the shared mesh | 449 MB | 0.3 s |
| On each object | 1377 MB | 1.2 s |

The extra memory grows with the number of copies. The change on the mesh changes all copies. Work on a copy of the scene, or set the old material back after the mask render.

## Leave out what the camera does not show

- For a close-up, hide the far plants and stones from the render: `obj.hide_render = True`, or exclude their collection from the view layer.
- Look at one frame after that. An object behind the camera can still give a shadow or a reflection.

## When preparation takes longer than sampling

- Cycles uses a light tree to choose lights in scenes with many lights. Building it takes time.
- Render the same frame with it off: `scene.cycles.use_light_tree = False`.
- Compare the time and the picture. Keep the setting only when it is faster and the noise is still acceptable. A mask layer usually needs no light sampling.
- Do not expect a gain in each scene. In the small test above it gave none. One field session named it as the cause of a 12 second preparation; that was not proved.

## Stop a wrong render

Stop only the Blender process that you started, by its process id. Another Blender window can hold work of the user.
