---
layout: Conceptual
title: Code examples - Microsoft Style Guide | Microsoft Learn
canonicalUrl: https://learn.microsoft.com/en-us/style-guide/developer-content/code-examples
uhfHeaderId: MSDocsHeader-StyleGuide
breadcrumb_path: /style-guide/breadcrumb/toc.json
feedback_system: Standard
no_index_ks: true
permissioned-type: public
ms.author: tfehr
author: tonyafehr
description: Describes code examples, which illustrate how to use a programming element to implement specific functionality.
ms.date: 2019-08-07T00:00:00.0000000Z
ms.topic: contributor-guide
ms.service: microsoft-writing-style-guide
locale: en-us
document_id: 8996e6d5-4e10-7737-d5c9-f87b2f49d895
document_version_independent_id: 21dc77b8-110f-3be4-40ec-ee08d2a28da3
updated_at: 2026-10-15T17:49:00.0000000Z
original_content_git_url: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/live/styleguide/developer-content/code-examples.md
gitcommit: https://github.com/MicrosoftDocs/microsoft-style-guide-pr/blob/e19faaaf06ae8153f1312ff58bfd021dcb25efeb/styleguide/developer-content/code-examples.md
git_commit_id: e19faaaf06ae8153f1312ff58bfd021dcb25efeb
site_name: Docs
depot_name: MSDN.styleguide
page_type: conceptual
toc_rel: ../toc.json
pdf_url_template: https://learn.microsoft.com/pdfstore/en-us/MSDN.styleguide/{branchName}{pdfName}
feedback_product_url: ''
feedback_help_link_type: ''
feedback_help_link_url: ''
word_count: 431
asset_id: developer-content/code-examples
moniker_range_name: 
monikers: []
item_type: Content
source_path: styleguide/developer-content/code-examples.md
cmProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/a3955c7b-f5ee-420d-aff5-d7119738f38b
- https://microsoft-devrel.poolparty.biz/DevRelOfferingOntology/c6f99e62-1cf6-4b71-af9b-649b05f80cce
spProducts:
- https://authoring-docs-microsoft.poolparty.biz/devrel/b31948f4-2f38-404b-ac93-c3c8c5b3ae33
- https://microsoft-devrel.poolparty.biz/DevRelOfferingOntology/3f56b378-07a9-4fa1-afe8-9889fdc77628
platformId: fd8a671a-430f-a213-9d2e-b6c7b3a2fea5
---

# Code examples - Microsoft Style Guide | Microsoft Learn

Code examples illustrate how to use a programming element to implement specific functionality. They might include:

- Simple, one-line examples interspersed with text.
- Short, self-contained examples that illustrate specific points.
- Long samples that illustrate multiple features, complex scenarios, or best practices.

Developers use code examples to:

- Assess a technology through its API during planning.
- Learn or explore a language or technology.
- Write and debug code.

Many developers copy example code from documentation into their own code or adapt code examples to their own needs.

To create useful code examples, identify tasks and scenarios that are meaningful for your audience, and then create examples that illustrate those scenarios. Code examples that demonstrate product features are useful only when they address the problems that developers are trying to solve.

**Guidelines for planning code examples**

- Create concise examples that exemplify key development tasks. Start with simple examples and build up complexity after you cover common scenarios.
- Prioritize frequently used elements and elements that may be difficult to understand or tricky to use.
- Don't use code examples to illustrate obvious points or contrived scenarios.
- Create code examples that are easy to scan and understand. Reserve complicated examples for tutorials and walkthroughs, where you can provide a step-by-step explanation of how the example works.
- Add an introduction to describe the scenario and explain anything that might not be clear from the code. List the requirements and dependencies for using or running the example.
- Provide an easy way for developers to copy and run the code. If the code example demonstrates interactive and animated features, consider providing a way for the developer to run the example directly from your content page.
- Use appropriate keywords, linking strategies, and other search engine optimization (SEO) techniques to improve the visibility and usability of the code examples. For example, add links to relevant code example pages and content pages to improve SEO across your content. See [Search and writing](../search-writing.md).

**Guidelines for writing code examples**

- Design code for reuse. Help developers determine what to modify. Add comments to explain details, but don't overdo it. Don't state the obvious.
- Show expected output, either in a separate section after the code example or by using code comments within the code example.
- Consider accessibility requirements for code that creates UI. For example, include alternate text for images.
- Write secure code. For example, always validate user input, never hard-code passwords in code, and use code-analysis tools to detect security issues.
- Show exception handling only when it's intrinsic to the example. Don't catch exceptions thrown when invalid arguments are passed to parameters.
- Always compile and test your code.