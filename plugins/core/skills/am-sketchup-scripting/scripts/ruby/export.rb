# am-sketchup-scripting: export.rb
# NOT VERIFIED ON A LIVE SKETCHUP.
#
# Exports the open copy to NEW files in the output folder. It never saves the model
# (no save, no save_copy). Selecting a scene for PNG changes only the open copy in memory.
# skp-run.ps1 starts SketchUp with -RubyStartup <this file> and passes the job in
# environment variables:
#   AM_SKP_INPUT   path of the copy that must be open
#   AM_SKP_OUT     output folder (exists, new)
#   AM_SKP_RESULT  path of the result JSON to write
#   AM_SKP_FORMAT  ifc | dae | dwg | obj | png
#   AM_SKP_UNITS   model | inch | foot | mm | cm | m   (used for OBJ only)
#   AM_SKP_QUIT    "1" = quit SketchUp when done
require 'json'

module AmSkpExport
  PRO_ONLY = %w[ifc dwg obj]   # dae needs no Pro per the Ruby API docs; png is not listed as Pro
  PNG_WIDTH = 1920
  PNG_HEIGHT = 1080
  SETTLE_SECONDS = 1.0         # wait after a scene change, so the animation is over

  def self.norm(path)
    path.to_s.tr('\\', '/').downcase
  end

  def self.write_result(hash)
    path = ENV['AM_SKP_RESULT']
    return if path.nil? || path.empty?
    tmp = path + '.tmp'
    File.open(tmp, 'w:UTF-8') { |f| f.write(JSON.pretty_generate(hash)) }
    File.rename(tmp, path)
  end

  def self.finish(result)
    write_result(result)
    return unless ENV['AM_SKP_QUIT'] == '1'
    UI.start_timer(0.5, false) { Sketchup.quit }
  end

  def self.file_row(path)
    { 'path' => path, 'bytes' => (File.exist?(path) ? File.size(path) : 0) }
  end

  def self.safe_name(text)
    text.to_s.gsub(/[^A-Za-z0-9._-]+/, '_')
  end

  # Options per format. Keys come from https://ruby.sketchup.com/file.exporter_options.html
  # Invalid options are silently ignored by SketchUp, so a wrong key does not raise.
  def self.options_for(format)
    case format
    when 'ifc'
      # IFC options exist from SketchUp 2026. Older versions use the default.
      Sketchup.version.to_i >= 26 ? { ifc_version: 'IFC 4', hidden_geometry: false } : {}
    when 'dae'
      { triangulated_faces: true, doublesided_faces: false, edges: false, texture_maps: true }
    when 'dwg'
      { acad_version: 'acad_2013', faces_flag: true, construction_geometry: false,
        dimensions: true, text: true, edges: true }
    when 'obj'
      { units: ENV['AM_SKP_UNITS'] || 'm', triangulated_faces: true, texture_maps: true }
    else
      {}
    end
  end

  def self.export_file(model, format, out_dir)
    base = safe_name(model.title.empty? ? 'model' : model.title)
    path = File.join(out_dir, "#{base}.#{format}")
    ok = model.export(path, options_for(format))
    { 'ok' => ok, 'file' => file_row(path) }
  end

  # PNG: one file for each scene, or one file for the current view when there are no scenes.
  # Scene changes animate, so each shot waits in a timer (not verified).
  def self.export_png(model, out_dir, done)
    view = model.active_view
    pages = model.pages.to_a
    rows = []
    if pages.empty?
      path = File.join(out_dir, 'view.png')
      ok = view.write_image(filename: path, width: PNG_WIDTH, height: PNG_HEIGHT, antialias: true)
      rows << { 'scene' => nil, 'ok' => ok, 'file' => file_row(path) }
      done.call(rows)
      return
    end
    step = lambda do |i|
      if i >= pages.length
        done.call(rows)
      else
        page = pages[i]
        model.pages.selected_page = page
        wait = (page.transition_time || 0).to_f + SETTLE_SECONDS
        UI.start_timer(wait, false) do
          path = File.join(out_dir, format('%02d_%s.png', i + 1, safe_name(page.name)))
          ok = view.write_image(filename: path, width: PNG_WIDTH, height: PNG_HEIGHT, antialias: true)
          rows << { 'scene' => page.name, 'ok' => ok, 'file' => file_row(path) }
          step.call(i + 1)
        end
      end
    end
    step.call(0)
  end

  def self.run(model)
    format = ENV['AM_SKP_FORMAT'].to_s
    out_dir = ENV['AM_SKP_OUT'].to_s
    meta = { 'mode' => 'export', 'format' => format, 'sketchup_version' => Sketchup.version,
             'is_pro' => Sketchup.is_pro? }
    unless %w[ifc dae dwg obj png].include?(format)
      return finish(meta.merge('ok' => false, 'error' => "Unknown format: #{format}"))
    end
    if PRO_ONLY.include?(format) && !Sketchup.is_pro?
      return finish(meta.merge('ok' => false, 'error' => "#{format} export needs SketchUp Pro."))
    end
    if format == 'png'
      export_png(model, out_dir, lambda do |rows|
        finish(meta.merge('ok' => rows.all? { |r| r['ok'] }, 'files' => rows))
      end)
    else
      row = export_file(model, format, out_dir)
      good = row['ok'] && row['file']['bytes'] > 0
      finish(meta.merge('ok' => good, 'files' => [row]))
    end
  rescue StandardError => e
    finish(meta.merge('ok' => false, 'error' => e.message, 'backtrace' => e.backtrace.first(5)))
  end

  # RubyStartup may run before the model is open (not verified), so wait for the copy.
  def self.start
    tries = 0
    timer_id = nil
    timer_id = UI.start_timer(1.0, true) do
      tries += 1
      model = Sketchup.active_model
      ready = model && norm(model.path) == norm(ENV['AM_SKP_INPUT'])
      if ready || tries > 90
        UI.stop_timer(timer_id)
        if ready
          run(model)
        else
          finish('ok' => false, 'mode' => 'export', 'error' => 'The copy did not open in 90 s.')
        end
      end
    end
  end
end

AmSkpExport.start
