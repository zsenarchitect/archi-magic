# am-sketchup-scripting: inventory.rb
# NOT VERIFIED ON A LIVE SKETCHUP.
#
# READ ONLY. This script reads the open model and writes one JSON file.
# It never saves the model and never changes geometry.
# skp-run.ps1 starts SketchUp with -RubyStartup <this file> on a COPY of the .skp file
# and passes the job in environment variables:
#   AM_SKP_INPUT   path of the copy that must be open
#   AM_SKP_RESULT  path of the result JSON to write
#   AM_SKP_QUIT    "1" = quit SketchUp when done
require 'json'

module AmSkpInventory
  MAX_ROWS = 2000   # cap for each list, so the JSON stays small
  UNIT_NAMES = { 0 => 'inches', 1 => 'feet', 2 => 'mm', 3 => 'cm', 4 => 'm' }

  def self.norm(path)
    path.to_s.tr('\\', '/').downcase
  end

  # Run a block. Return nil if it raises, so one odd entity does not stop the inventory.
  def self.safe
    yield
  rescue StandardError
    nil
  end

  def self.write_result(hash)
    path = ENV['AM_SKP_RESULT']
    return if path.nil? || path.empty?
    tmp = path + '.tmp'
    File.open(tmp, 'w:UTF-8') { |f| f.write(JSON.pretty_generate(hash)) }
    File.rename(tmp, path)   # the helper waits for the final name only
  end

  def self.bounds_of(entity)
    b = entity.bounds
    { 'min_in' => b.min.to_a, 'max_in' => b.max.to_a }   # SketchUp lengths are inches
  end

  def self.collect(model)
    out = {}
    out['sketchup_version'] = Sketchup.version
    out['is_pro'] = safe { Sketchup.is_pro? }
    out['title'] = model.title
    out['path'] = model.path
    out['modified'] = model.modified?

    units = model.options['UnitsOptions']
    out['units'] = {
      'internal' => 'inches',
      'length_unit' => UNIT_NAMES[units['LengthUnit']] || units['LengthUnit'],
      'length_precision' => units['LengthPrecision']
    }

    # Entities at the model root, counted by class name
    counts = Hash.new(0)
    model.entities.each { |e| counts[e.class.name] += 1 }
    out['root_entity_counts'] = counts

    # Groups and component instances at the model root
    groups = []
    instances = []
    model.entities.each do |e|
      if e.is_a?(Sketchup::Group)
        next if groups.length >= MAX_ROWS
        groups << { 'name' => e.name, 'definition' => e.definition.name,
                    'tag' => safe { e.layer.name } }.merge(safe { bounds_of(e) } || {})
      elsif e.is_a?(Sketchup::ComponentInstance)
        next if instances.length >= MAX_ROWS
        instances << { 'name' => e.name, 'definition' => e.definition.name,
                       'tag' => safe { e.layer.name } }.merge(safe { bounds_of(e) } || {})
      end
    end
    out['root_groups'] = groups
    out['root_component_instances'] = instances

    # Component definitions with instance counts
    defs = []
    model.definitions.each do |d|
      next if d.image?
      next if defs.length >= MAX_ROWS
      defs << { 'name' => d.name, 'is_group' => d.group?,
                'instances' => d.count_instances,
                'used_instances' => safe { d.count_used_instances },
                'entities' => d.entities.length }
    end
    out['definitions'] = defs

    # Tags (called layers in older SketchUp)
    out['tags'] = model.layers.map { |l| { 'name' => l.name, 'visible' => l.visible? } }

    # Materials
    mats = []
    model.materials.each do |m|
      next if mats.length >= MAX_ROWS
      mats << { 'name' => m.name, 'rgba' => safe { m.color.to_a },
                'alpha' => m.alpha, 'has_texture' => !m.texture.nil? }
    end
    out['materials'] = mats

    # Scenes (pages)
    out['scenes'] = model.pages.map { |p| { 'name' => p.name, 'hidden' => safe { p.hidden? } } }
    out
  end

  def self.finish(result)
    write_result(result)
    return unless ENV['AM_SKP_QUIT'] == '1'
    # Quit after the file is written. Code after Sketchup.quit may not run.
    UI.start_timer(0.5, false) { Sketchup.quit }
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
          begin
            data = collect(model)
            finish({ 'ok' => true, 'mode' => 'inventory', 'data' => data })
          rescue StandardError => e
            finish({ 'ok' => false, 'mode' => 'inventory', 'error' => e.message,
                     'backtrace' => e.backtrace.first(5) })
          end
        else
          finish({ 'ok' => false, 'mode' => 'inventory',
                   'error' => 'The copy did not open in 90 s.',
                   'open_model_path' => model ? model.path : nil })
        end
      end
    end
  end
end

AmSkpInventory.start
