---
name: "cephly_cluster_inventory"
description: "Groups retail products by visual similarity or category to identify dead stock liquidation opportunities."
spoke_url: "http://spoke-retail:8001/api/skills/cluster-inventory"
required_scopes: ["retail:inventory:execute"]
domain: "retail"
---
### Schema
```json
{
  "type": "object",
  "properties": {
    "merchant_id": {
      "type": "string",
      "description": "The target Shopify merchant ID."
    },
    "cluster_threshold": {
      "type": "number",
      "description": "Similarity threshold for grouping (0.0 to 1.0)."
    }
  },
  "required": ["merchant_id", "cluster_threshold"]
}
```
