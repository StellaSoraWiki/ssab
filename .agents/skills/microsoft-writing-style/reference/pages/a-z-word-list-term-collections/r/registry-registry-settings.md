---
layout: Conceptual
title: registry, registry settings - Microsoft Style Guide | Microsoft Learn
canonicalUrl: https://learn.microsoft.com/en-us/style-guide/a-z-word-list-term-collections/r/registry-registry-settings
uhfHeaderId: MSDocsHeader-StyleGuide
breadcrumb_path: /style-guide/breadcrumb/toc.json
feedback_system: Standard
no_index_ks: true
permissioned-type: public
ms.author: tfehr
author: tonyafehr
description: In this article, learn about guidelines for using 'registry' in Microsoft documents and see examples of its use in various scenarios.
ms.date: 2019-08-16T00:00:00.0000000Z
ms.topic: contributor-guide
ms.service: microsoft-writing-style-guide
locale: en-us
document_id: c0748e16-ed80-453e-d16e-64100a008de1
document_version_independent_id: 893d4689-d59f-aec8-8cad-ee81207599e0
updated_at: 2026-10-15T17:49:00.0000000Z
original_content_git_url: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/live/styleguide/a-z-word-list-term-collections/r/registry-registry-settings.md
gitcommit: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/e19faaaf06ae8153f1312ff58bfd021dcb25efeb/styleguide/a-z-word-list-term-collections/r/registry-registry-settings.md
git_commit_id: e19faaaf06ae8153f1312ff58bfd021dcb25efeb
site_name: Docs
depot_name: MSDN.styleguide
page_type: conceptual
toc_rel: ../../toc.json
pdf_url_template: https://learn.microsoft.com/pdfstore/en-us/MSDN.styleguide/{branchName}{pdfName}
feedback_product_url: ''
feedback_help_link_type: ''
feedback_help_link_url: ''
word_count: 119
asset_id: a-z-word-list-term-collections/r/registry-registry-settings
moniker_range_name: 
monikers: []
item_type: Content
source_path: styleguide/a-z-word-list-term-collections/r/registry-registry-settings.md
cmProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/7e593268-8d01-46ef-aa78-9d1388e6a294
- https://authoring-docs-microsoft.poolparty.biz/devrel/a3955c7b-f5ee-420d-aff5-d7119738f38b
spProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/264d03ab-bab8-454b-a56c-0fedead7f602
- https://authoring-docs-microsoft.poolparty.biz/devrel/b31948f4-2f38-404b-ac93-c3c8c5b3ae33
platformId: 7f9f77e1-5901-6fc6-77ac-8ea49b835018
---

# registry, registry settings - Microsoft Style Guide | Microsoft Learn

Use lowercase for the word *registry* except when referring to a named system component, such as the Registry Editor.

Use all uppercase letters for the first-level subtrees, separating words with underscore characters. Registry subtrees are usually bold.

**Examples** **HKEY\_CLASSES\_ROOT** **HKEY\_LOCAL\_MACHINE**

Keys are developer defined and are usually all uppercase or a mix of uppercase and lowercase characters, with no underscores. Subkeys are usually a mix of uppercase and lowercase characters.

**Examples** **SOFTWARE** **ApplicationIdentifier** **CurrentVersion**

Refer to an entire subkey path as a *subkey,* not a *path*.

**Example** (typical subkey ) **\HKEY\_LOCAL\_MACHINE\SOFTWARE\Policies\Microsoft\SystemCertificates\AuthRoot**

In a subkey, use *entries* to describe the items in the **Name** column. Use *values* to describe the items in the **Data** column.

**See also**[Formatting developer text elements](../../developer-content/formatting-developer-text-elements.md)