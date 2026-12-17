# D5 Works MCP: asset shortlist only

D5 Works is the D5 asset market. It offers an official MCP server
for outside agents. This skill uses it for one job: build a short
list of free assets for the user to pick from. Nothing more.

## The three tools

| Tool | What it does |
|---|---|
| `search_free_products` | Search free assets by keyword |
| `get_free_product_detail` | Read one asset: name, type, size, preview |
| `create_free_download_url` | Make a temporary download link |

The server is a remote Streamable HTTP MCP endpoint. It needs an
API key from the user's D5 account. The user sets the key up in
their own MCP client config. Never ask the user to paste the key
into chat, and never write it into a plan, report or hand-off.

Vendor docs: https://docs.d5render.com/works/mcp

## Shortlist workflow

1. Ask what asset the user needs, with AskUserQuestion. Ask for the
   type (plant, furniture, material), the style and the count.
2. Search with `search_free_products`. Keep the list short.
3. Read details for the best candidates with
   `get_free_product_detail`.
4. Show a short table: name, type, size and preview link. Let the
   user pick.
5. For a picked asset, make the link with
   `create_free_download_url`. Give the link to the user.
6. The user downloads and places the asset. In SketchUp, a picked
   model file can enter through an approved import step in the plan.
   In Rhino and Revit, placement stays manual.

## Hard boundaries

- The MCP does not place assets. It cannot put an asset into a
  scene, at any position, by any ID.
- The MCP does not render. Rendering goes through D5 Lite.
- D5A files are outside the MCP tool scope. Do not promise them.
- Only free products are in scope. Paid assets stay in the market UI.
- A product ID from the MCP is for the shortlist record only. No
  tool here can place by ID, so never write a plan that tries.
