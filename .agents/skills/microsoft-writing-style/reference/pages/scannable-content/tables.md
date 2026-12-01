---
layout: Conceptual
title: Tables - Microsoft Style Guide | Microsoft Learn
canonicalUrl: https://learn.microsoft.com/en-us/style-guide/scannable-content/tables
uhfHeaderId: MSDocsHeader-StyleGuide
breadcrumb_path: /style-guide/breadcrumb/toc.json
feedback_system: Standard
no_index_ks: true
permissioned-type: public
ms.author: tfehr
author: tonyafehr
description: Discusses tables, which make complex information easier to understand by presenting it in a clear structure.
ms.date: 2023-03-10T00:00:00.0000000Z
ms.topic: contributor-guide
ms.service: microsoft-writing-style-guide
locale: en-us
document_id: 93374151-0c82-7a5b-8549-dc0727aa3836
document_version_independent_id: 44f32009-2345-9d76-3d0d-cc3591b6a2f8
updated_at: 2026-10-15T17:49:00.0000000Z
original_content_git_url: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/live/styleguide/scannable-content/tables.md
gitcommit: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/e19faaaf06ae8153f1312ff58bfd021dcb25efeb/styleguide/scannable-content/tables.md
git_commit_id: e19faaaf06ae8153f1312ff58bfd021dcb25efeb
site_name: Docs
depot_name: MSDN.styleguide
page_type: conceptual
toc_rel: ../toc.json
pdf_url_template: https://learn.microsoft.com/pdfstore/en-us/MSDN.styleguide/{branchName}{pdfName}
feedback_product_url: ''
feedback_help_link_type: ''
feedback_help_link_url: ''
word_count: 572
asset_id: scannable-content/tables
moniker_range_name: 
monikers: []
item_type: Content
source_path: styleguide/scannable-content/tables.md
cmProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/a3955c7b-f5ee-420d-aff5-d7119738f38b
spProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/b31948f4-2f38-404b-ac93-c3c8c5b3ae33
platformId: b021c7ff-c25c-c94d-1726-6428935fb7fd
---

# Tables - Microsoft Style Guide | Microsoft Learn

Tables make complex information easier to understand by presenting it in a clear structure. In a table, data is arranged into two or more rows (plus a header row) and two or more columns. Don't use a table just to present a list of items that are similar. Use a list instead.

| **Tables are sometimes useful for** | **Example** |
| --- | --- |
| Data or values | Text formats and their associated HTML codes |
| Simple instructions | User interface actions and their associated keyboard shortcuts |
| Categories of things with examples | SKUs and the products they include |
| Collections of things with two or more attributes | Event dates with times and locations |

## Content

Make sure the purpose of the table is clear. If necessary, include a table title or brief introduction.

Place information that identifies the contents of a row in the leftmost column of the table. For example, in a table that describes commands, put the command names in the left column.

Make entries in a table parallel. For example, make all the items within a column a noun or a phrase that starts with a verb.

**Example**

| Function | Description |
| --- | --- |
| AddUsersToEncryptedFile | Adds user keys to the specified encrypted file |
| Cancello | Cancels all pending input and output (I/O) operations that are issued by the calling thread for the specified file |
| CancelloEx | Marks any outstanding I/O operations for the specified file handle |
| GetTempFileName | Creates a name for a temporary file |

Don’t leave a cell blank or use an em dash to indicate there’s no entry for that cell. Instead, use *Not applicable* or *None.*

Keep responsive design in mind. Limit the number of columns and keep the text in each cell brief—ideally one line. To learn more, see [Responsive content](../responsive-content.md).

Balance row height by increasing the width of text-heavy columns and reducing the width of columns with minimal text.

## Header rows

If the first row of your table contains column headers, you have a header row. Distinguish the text in the header row from the rest of the text in the table. For example, make it larger, bolder, or a different color.

Column headers identify the data each column contains. Make headers precise for usability. For example, don't use "Name". Instead, make column headers specific as in "Group" or "Employee". (While screen readers use header information to identify rows and columns, specificity helps all users find the information they're looking for.)

Don’t organize a table so that the column header forms a complete sentence when combined with the cell contents. This can make the table difficult to localize.

In long tables, make sure the header row is always visible. For example, on the web, use a fixed header row that stays in place during scrolling. Or, in a downloadable document, occasionally repeat the header row. Some authoring tools provide a way to do this automatically. In Microsoft Word, select the header row. On the **Layout** tab under **Table Tools**, select **Repeat Header Rows**.

## Capitalization

Use sentence-style capitalization for the table title and each column header. Use sentence-style capitalization for the text in cells unless there’s a reason not to (for example, keywords that must be lowercase).

## Punctuation

If there’s text that introduces the table, it should be a complete sentence and end with a period, not a colon.

Don’t use ellipses at the end of column headers.

For the text in cells, use periods or other end punctuation only if the cells contain complete sentences or a mixture of fragments and sentences.