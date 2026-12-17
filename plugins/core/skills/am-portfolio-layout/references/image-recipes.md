# Image recipes: extend an image, take a still from a video

Use these two recipes in step 3 of `SKILL.md` ("Check the images"), when an image has the wrong shape or does not exist as a still. Issue: #493. `<skill folder>` is the folder of `SKILL.md`.

Status: `scripts/extend_check.py` has pytest tests on made-up images. The steps that use an outside image generator or a headless browser are **Not verified**. Nobody has run them for this page. Owed: one run of each recipe on a Windows PC with Edge or Chrome (name the browser version), and one run of the extend recipe with a real generator output.

## Recipe 1: extend an image and keep the original pixels

Use it when a rendering is too narrow or too short for the page, and the user agrees to a generated border.

1. Get the page box from step 1 and the image size. Work out how many pixels must be added on each side. Ask the user which sides may grow. Keep the original at the same scale.
2. Write a prompt for an outside image generator. Give the generator the original and the target size. Say: extend the borders only, keep the centre, continue the light, the horizon and the materials. The user runs the generator. Do not send the image anywhere yourself.
3. Paste the original back on top of the generated image, at its exact place, with no resize and no filter. The generator often changes the centre a little. This step puts the true pixels back. Use Pillow: `ext.paste(original, (x, y))`. Write the pixel offset `x,y` down. If the offset is not known, find it by image matching, then check it in step 4. Do not guess it.
4. Check the result:
   `python "<skill folder>/scripts/extend_check.py" "<original>" "<extended>" --offset <x>,<y> [--save-diff "<diff.png>"]`
   The max difference inside the original area must be 0. Exit code 0 is a pass. Exit code 1 means the original pixels changed: paste again. Exit code 2 means bad input or no Pillow. The script also prints the size of each generated border.
5. Look at the four seams at 100 % (1:1). A hard line, a colour step or a repeated pattern at a seam is a finding. Report it. Fix it with a smaller border, a new generator run, or a crop.
6. Mark the generated border in the image list of the storyboard: file name, "extended", the border sizes, and the offset. The page must not hide that the border is generated. Ask the user whether the award rules allow generated image content. Do not decide it.
7. Run `image_check.py` (step 3 of `SKILL.md`) on the extended file at the placed size.

A pass of `extend_check.py` proves only that the original pixels are unchanged. It does not judge the generated border.

## Recipe 2: one still from a video

Use it when the user wants a picture from an animation, for example a camera pan. Ask the user for a source render or a source frame first. Stitching a video pan into one image is unreliable. A pan has perspective, so the frames do not line up. Offer the single best frame first. Offer a stitched pan only as an option, and only if no source image exists.

1. Find the tools that exist. Run `ffmpeg -version`. Run `py -3 -c "import cv2"`, `py -3 -c "import av"` and `py -3 -c "import imageio"`. If one tool works, use it for single frames at the given times. Do not install a package without the user's yes.
2. If no tool exists, use a headless browser. Edge and Chrome both have a headless mode. Not verified: the video codec must be one that the browser plays (H.264 MP4 and WebM usually play in Edge and Chrome). Say so if the video does not play.
3. Serve the folder from `http://127.0.0.1` (for example `py -3 -m http.server <port> --bind 127.0.0.1` in a copy folder). A `file://` page taints the canvas, and the pixels cannot be read back. Ask the user before you copy a large file. Never change the original video.
4. Write a small page with a `<video>` element, a canvas of the video size, and a list of times. For each time: set `video.currentTime`, wait for the `seeked` event, call `ctx.drawImage(video, 0, 0)`, and read `canvas.toDataURL("image/png")`. Save each frame as a PNG in the work folder. Name the file with the time.
5. Take the frames at the times the user gives. If the user gives no time, take a frame every second, show them as a contact sheet, and ask which one is best. Offer that frame first.
6. Check each frame with `image_check.py` (size, resolution, grey band). A video is often smaller than the page needs. Say the DPI before the frame goes into the storyboard.
7. Stitching a pan is an option, not the default. Say before you start: a pan has perspective and parallax (near and far objects shift by different amounts). Moving objects, a change of light or a zoom also stop a clean stitch. The result can have ghost edges or bent lines. A flat facade shot with a slow, level pan may work. Show the user the stitched result next to the best single frame. Keep the single frame as the fallback.
8. Mark the source in the image list: video file, time, and "still from video".

Do not delete the work folder or run a cleanup command unless the user asked for it. In #493 a denied cleanup command stopped the work.
