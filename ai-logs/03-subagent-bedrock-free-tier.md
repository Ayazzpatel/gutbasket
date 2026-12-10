# Sub-agent — AWS free tier for Bedrock (web fetch)

Exported from Claude Code (`~/.claude/projects/…/<session>.jsonl`). User prompts and assistant replies are complete. Tool calls and tool results are shortened. Internal reasoning blocks are left out. Secrets, tokens and the user's email are redacted.

---
## 👤 User · 2026-12-11 17:31 UTC

Read https://aws.amazon.com/free/ and https://aws.amazon.com/bedrock/pricing/ . Answer concisely: (1) Does the AWS Free Tier include any free usage of Amazon Bedrock, specifically Anthropic Claude models? (2) Do the new-account AWS Free Tier credits (e.g. $100/$200 credits) apply to Amazon Bedrock and to third-party models like Anthropic Claude (sold via AWS Marketplace or not)? Quote the relevant lines. (3) If the Bedrock pricing page lists on-demand prices for Claude Haiku 5.5 and Claude Opus 5.5 (or the latest Haiku/Opus), give the input/output price per 1M tokens. Say clearly if something is not stated on the pages.

**Tool: WebFetch** ```
{
 "url": "https://aws.amazon.com/free/",
 "prompt": "Does the AWS Free Tier include any free usage of Amazon Bedrock or Anthropic Claude models? Quote the relevant lines verbatim about Bedrock, and describe what the new-account credits ($100/$200) apply to, including whether third-party models or AWS Marketplace products are covered. Say clearly if not stated."
}
```

**Tool: WebFetch** ```
{
 "url": "https://aws.amazon.com/bedrock/pricing/",
 "prompt": "List on-demand prices per 1M input and output tokens for all Anthropic Claude models shown, especially Claude Haiku 5.5 and Claude Opus 5.5 (or the latest Haiku and Opus versions listed). Also note whether the page mentions free tier usage for Bedrock. Say clearly if a model or price is not stated."
}
```

<details><summary>result</summary>

```
Fetched https://aws.amazon.com/free/ from a non-preapproved source (HTTP 200 OK, text/markdown, 6591 characters).
<fetched-web-content>
AWS Free Tier  
* [Overview](/free/?p=ft&z=subnav&loc=2)
* Free Tier Categories  
* Featured Offers for Business  
* [Terms and Conditions](/free/terms/?p=ft&z=subnav&loc=6)
* More  

# AWS Free Tier

Get started for free with up to $200 in credits  
[Create a free account](https://signin.aws.amazon.com/signup?request_type=builderId)  
[Start building in console](https://console.aws.amazon.com/console/home/)  

## Get up to $200 in credits for new customers

When you create a new AWS Free Tier account, you get $100 in credits immediately. As you explore key services, you can earn up to $100 more. That's up to $200 over 6 months to build, break things, and experiment with no charges and no surprise bills on the Free plan. The account closes on its own 6 months after you open it or when your credits run out, whichever comes first. You won't be charged unless you convert to a Paid plan.  
Play  
![Missing alt text value](https://d1.awsstatic.com/onedam/marketing-channels/website/aws/en_US/events/approved/images/aws-free-tier-youtube-thumb-1280x720.e8a
… [5550 more characters cut]
```

</details>

<details><summary>result</summary>

```
Fetched https://aws.amazon.com/bedrock/pricing/ from a non-preapproved source (HTTP 200 OK, text/html, 118866 characters, truncated to the first 39952, then a model-extracted summary of the rest).
<fetched-web-content>
          Amazon Bedrock Pricing                                                                        [Skip to main content](#aws-page-content-main)

[](/?nc2=h_home)

*   Filter: All
    

*   English
*   [Contact us](/contact-us/?nc2=h_ut_cu)
*   [AWS Marketplace](/marketplace?nc2=h_utmp)
*   Support
*   My account

*   [](/?nc2=h_home)
*   [
    
    re:Invent
    
    
    
    ](/best-of-reinvent/?nc2=h_l1_f)
*   Discover AWS
    
*   Products
    
*   Solutions
    
*   Pricing
    
*   Resources
    

*   Search
    
    Filter: All
    
*   [
    
    Sign in to console
    
    ](https://console.aws.amazon.com/console/home/?nc2=h_si&src=header-signin)
*   [Create account](https://signin.aws.amazon.com/signup?request_type=builderId)

Explore topics

[

2026 re:Invent launches

Every new service and feature from re:Invent 2026

![Every new service and feature from re:Invent 2026](https://d1.awsstatic.com/onedam/marketing-channels/website/aws/en_US/homepage/g
… [40194 more characters cut]
```

</details>

**Tool: SubagentHandback** ```
{
 "message": "Sources read: https://aws.amazon.com/free/ (HTTP 200) and https://aws.amazon.com/bedrock/pricing/ (HTTP 200, 118,866 chars; only the first ~40,000 chars were read verbatim, and the rest came as a model-extracted summary). Both are non-preapproved sources, so quotes are kept short.\n\n(1) Free Tier and Bedrock / Claude\n- The Free Tier page lists Amazon Bedrock under \"Explore our offers\" with the tag \"Available on both plans\" and the description \"The easiest way to build and scale generative AI applications with foundation models\".\n- The page does not state any Bedrock free-usage quantity (no free tokens or free requests).\n- It does not mention Anthropic Claude models at all.\n- Amazon Bedrock AgentCore is tagged \"Paid plan exclusive\" on the same page.\n- The Bedrock pricing page does not mention a free tier for Bedrock. Per the model-extracted summary of the unread part, it lists some items as free (certain Guardrails filters, and parts of Knowledge Bases), but not a general Bedrock free tier. Treat that as unverified.\n\n(2) New-account credits\n- Free Tier page: \"you get $100 in credits immediately\" and \"you can earn up to $100 more\", for up to $200 over 6 months.\n- The plan comparison table shows \"Receive up to $200 USD free credits\" for the Free plan and \"Promotional Credits ... Not eligible\" for the Free plan.\n- Neither page says whether the credits can be used on Bedrock or on third-party models such as Anthropic Claude, and neither sa
… [1337 more characters cut]
```

<details><summary>result</summary>

```
{"success":true,"message":"Report delivered to your caller."}
```

</details>

