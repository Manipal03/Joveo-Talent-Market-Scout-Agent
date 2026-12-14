[![Talent Market Scout | Open the live demo](docs/scout-banner.svg)](https://joveo-talent-market-scout-agent.vercel.app/)

<p align="center">
  <a href="https://joveo-talent-market-scout-agent.vercel.app/#dallas"><strong>Explore Dallas</strong></a> &nbsp; &middot; &nbsp;
  <a href="https://joveo-talent-market-scout-agent.vercel.app/#bangalore"><strong>Explore Bangalore</strong></a> &nbsp; &middot; &nbsp;
  <a href="docs/guide.md"><strong>Run locally</strong></a>
</p>

## Try Scout in a minute

**No sign-in required.** Open the [Dallas brief](https://joveo-talent-market-scout-agent.vercel.app/#dallas) and select **Python** to see the 6 ads behind that skill. Of 20 ads reviewed, 19 matched the role. Too few disclosed comparable pay to recommend a salary range.

[![Dallas dashboard showing hiring outlook, skill counts and the limits of the pay evidence](docs/scout-dashboard.png)](https://joveo-talent-market-scout-agent.vercel.app/#dallas)

**Try your own search.** Choose **New search** and enter `Engineer, Texas`. When Scout asks for details, reply `Data Engineer, Dallas, Texas`. Review the titles and approve the plan. You can download the finished brief as JSON or Markdown.

## How it works

Scout uses **LangGraph** to pause for missing details and resume on the same thread. A **LangChain** tool searches Adzuna. If too few ads match, Scout widens the search up to twice.

The model extracts skills from each ad. **Python** removes duplicates and calculates pay statistics. One **Pydantic** brief powers both downloads.

<details>
<summary><strong>View the agent architecture</strong></summary>

![Scout workflow with clarification, plan approval, analysis and search expansion](docs/scout-architecture.svg)

[Editable Excalidraw diagram](docs/scout-architecture.excalidraw) &middot; [Design decisions and failure modes](WRITEUP.md)

</details>

## Inspect the evidence

| Saved run | Matches | Downloads |
| --- | ---: | --- |
| Bangalore &middot; Data Analyst | 20 of 20 | [Brief](samples/clear/brief.md) &middot; [JSON](samples/clear/brief.json) |
| Dallas &middot; Data Engineer after clarification | 19 of 20 | [Brief](samples/ambiguous/brief.md) &middot; [JSON](samples/ambiguous/brief.json) |

**Limits.** Scout measures activity in [Adzuna](https://www.adzuna.com/) listings. It cannot measure candidate supply or total vacancies. Ads expire, so fresh results will vary.

[Setup and CLI](docs/guide.md#run-locally) &middot; [Tests](docs/guide.md#verify) &middot; [Deployment](docs/guide.md#deploy-from-github-on-vercel) &middot; [Design notes](WRITEUP.md)

Built by [Manipal](https://github.com/Manipal03) for the Joveo AI Enablement Engineer Fellowship.
