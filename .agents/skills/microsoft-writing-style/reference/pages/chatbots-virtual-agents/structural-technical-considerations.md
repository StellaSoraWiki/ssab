---
layout: Conceptual
title: Structural and technical considerations - Microsoft Style Guide | Microsoft Learn
canonicalUrl: https://learn.microsoft.com/en-us/style-guide/chatbots-virtual-agents/structural-technical-considerations
uhfHeaderId: MSDocsHeader-StyleGuide
breadcrumb_path: /style-guide/breadcrumb/toc.json
feedback_system: Standard
no_index_ks: true
permissioned-type: public
ms.author: tfehr
author: tonyafehr
description: Discusses clarify intent before acting, on structural and technical considerations, until you're sure your bot can reliably interpret conversational cues.
ms.date: 2019-02-21T00:00:00.0000000Z
ms.topic: contributor-guide
ms.service: microsoft-writing-style-guide
locale: en-us
document_id: d1296220-8d59-02c9-907b-69c4bec13029
document_version_independent_id: 30dbda1d-94b8-c504-751a-7ce9eae80d4e
updated_at: 2026-10-15T17:49:00.0000000Z
original_content_git_url: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/live/styleguide/chatbots-virtual-agents/structural-technical-considerations.md
gitcommit: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/e19faaaf06ae8153f1312ff58bfd021dcb25efeb/styleguide/chatbots-virtual-agents/structural-technical-considerations.md
git_commit_id: e19faaaf06ae8153f1312ff58bfd021dcb25efeb
site_name: Docs
depot_name: MSDN.styleguide
page_type: conceptual
toc_rel: ../toc.json
pdf_url_template: https://learn.microsoft.com/pdfstore/en-us/MSDN.styleguide/{branchName}{pdfName}
feedback_product_url: ''
feedback_help_link_type: ''
feedback_help_link_url: ''
word_count: 261
asset_id: chatbots-virtual-agents/structural-technical-considerations
moniker_range_name: 
monikers: []
item_type: Content
source_path: styleguide/chatbots-virtual-agents/structural-technical-considerations.md
cmProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/a3955c7b-f5ee-420d-aff5-d7119738f38b
spProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/b31948f4-2f38-404b-ac93-c3c8c5b3ae33
platformId: cec5a7ba-01df-ac7e-c28c-542e6e671dfc
---

# Structural and technical considerations - Microsoft Style Guide | Microsoft Learn

## Clarify intent before acting

Until you're sure your bot can reliably interpret conversational cues, it should:

- Confirm the customer's intent: "You need to reset your password. Is that right?"
- Clarify and disambiguate the customer's input when necessary: "OK, we'll reset your password. But first, I'd like to know more. Did you forget your password, or are you concerned that someone else has your password? You can say, "I forgot," or "My account is compromised."

Be careful not to overdo it, though. It's better not to annoy the customer with a needless prompt unless misunderstanding the request could cause damage.

## Use buttons and other UI structure to keep users on track

- Prompt users with actionable statements and buttons to guide the conversation.
- Offer suggestions when the bot is "confused" about what the user's request is.

## Pace the conversation carefully

- Break up messages into separate, readable blocks to make the pace of the conversation feel more natural.
- Make sure the bot doesn't respond so quickly that it rushes the customer. Add a minimum delay if necessary.

## Accommodate alternative word order and incomplete requests

The bot should be able to recognize the customer's request, regardless of how it's phrased.

## Conclude the conversation when the request is resolved

Mimic the sense of closure typical in human-to-human interaction by wrapping up the conversation. For example: "Is there anything else I can help you with? [No.] OK, then. Have a great day!" Having a sense of completion helps the customer feel like there's a shared goal, reinforces the positive experience, and builds confidence in using the bot.