# MasterFormat, UniFormat, and OmniClass

The three systems come from the same CSI/CSC family. They answer
three different questions. A North American project often uses all
three. It is not a choice of one.

| | MasterFormat | UniFormat | OmniClass |
|---|---|---|---|
| It classifies | Work results: what a contractor delivers, by trade, material, and method | Functional elements: what a part of the building does, with no material yet | The built environment over its life: 15 tables for facilities, spaces, elements, products, activities, roles |
| Structure | 50 divisions (00-49), then six-digit sections | Letter groups A-G and Z: A substructure, B shell, C interiors, D services, E equipment and furnishings, F special construction and demolition, G sitework; then levels, for example B3010 roof coverings | 15 tables. Table 21 (Elements) builds on UniFormat. Table 22 (Work Results) builds on MasterFormat |
| Typical phase | Late design development, construction documents, bidding, construction, closeout | Concept, schematic design, early estimates | Data management over the life of the asset |
| Typical use | Spec book order, bid packages, cost codes, submittal logs, keynotes | Elemental estimates, option comparison, performance specs | Product classification, facility management, links between data tables |
| In Revit | Usually a custom parameter or the keynote | The Assembly Code parameter | The OmniClass Number parameter |
| One line | "Who builds it, and with what?" | "What does this part do, and what does it cost before materials are set?" | "What is this thing in the asset record?" |

## Which one to use

- Write a spec, split bid packages, find a section number, or read
  a keynote or submittal log: use MasterFormat.
- Estimate early, compare options by system, or price a part before
  its material is set: use UniFormat. An exterior wall starts as
  one element (B2010). Later it splits into MasterFormat sections
  in 04, 07, 08, and 09.
- Set BIM classification parameters, build a product library, or
  code assets for operations: use OmniClass. Its element and work
  result tables align with UniFormat and MasterFormat, so you do
  not start a new system.

The three codes for one wall do not translate into each other.
They complete each other. UniFormat says it is an exterior wall
element. MasterFormat says four packages build it: masonry,
insulation, window, and finish. OmniClass says what it is in the
asset record.

Notes:

- UniFormat also exists as ASTM E1557 (UNIFORMAT II). Its levels
  differ a little from the CSI/CSC edition. Name the edition when
  you cite it.
- The British system is Uniclass. Do not mix the names Uniclass
  and OmniClass.
