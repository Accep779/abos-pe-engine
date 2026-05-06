---
name: temenos_adaptor
description: Normalizes Temenos T24 bank export formats.
---
# Temenos Adaptor Skill

Use this skill when processing CSV files from a Temenos banking system. 
The core mapping is:
- CUSTOMER.ID -> client_id
- VALUE.DATE -> date
- AMOUNT.LCY -> amount
- WORKING.BALANCE -> balance
