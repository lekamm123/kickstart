# Research

What already exists, what it leaves open, and which tools fit the job. Pages were read on
2026-12-28. Prices and features change.

## Existing products

| Kind | Examples | What it does well | What it leaves open for a beginner |
|---|---|---|---|
| Education sites | [Investor.gov](https://www.investor.gov/), [Investopedia](https://www.investopedia.com/), [Khan Academy](https://www.khanacademy.org/college-careers-more/financial-literacy) | Free, broad explanations | The reader must know what to look for, and the text does not use their own figures |
| Robo-advisers | [Betterment](https://www.betterment.com/pricing), [Wealthfront](https://www.wealthfront.com/pricing) | Build and manage a portfolio from an online questionnaire | They manage money for a fee, and explaining concepts is not their main job |
| General AI chatbots | ChatGPT, Gemini, Claude | Answer any wording, and can follow up | The user cannot easily tell a sourced figure from an invented one |

**On robo-advisers.** The SEC describes them as automated digital investment advisory programs
that collect goals, time horizon, income and risk tolerance through a questionnaire
([investor bulletin](https://investor.gov/additional-resources/news-alerts/alerts-bulletins/investor-bulletin-robo-advisers)).
They are [registered investment advisers](https://www.sec.gov/newsroom/press-releases/2017-52)
with legal duties to clients. Betterment lists $5 a month or 0.25% a year for its standard
investing accounts, and Wealthfront lists 0.25% a year for its main portfolio, both before the
fees of the funds they hold.

### What this meant for FinAssist

| Finding | Decision |
|---|---|
| Managing money needs registration and a duty to the client | FinAssist teaches only. It refuses trades and stock picks, and every answer has a disclaimer. |
| Education sites do not use the reader's figures | Calculators work on the user's own income, savings, goals and holdings |
| Beginners do not know the right search word | A supervisor routes plain questions, search works by meaning, and there is a glossary |
| Chatbots can invent figures | Python does all arithmetic, and code checks dollar amounts and citations before an answer is shown |
| Fund fees are easy to miss | The Portfolio tab shows each fund's expense ratio and the yearly cost in dollars |

## Frameworks

| | LangChain | LangGraph | CrewAI |
|---|---|---|---|
| What it is | An agent framework: models, tools and a ready-made agent loop | A low-level runtime where workflows are graphs of state, nodes and edges | A framework of agents with roles, grouped into crews that carry out tasks |
| Who decides the next step | Usually the model, inside the agent loop | Your code, through edges and conditional edges. A model can take part. | The order of tasks, or a manager model in the hierarchical process. Its Flows feature adds branching in code. |
| Memory between turns | Through LangGraph | Checkpointers save the state of each conversation | State management in Flows |
| Best fit | One agent with several tools | Several steps that must happen in a controlled order | Quick prototypes of role-based teamwork |

Sources: [LangChain](https://docs.langchain.com/oss/python/langchain/overview),
[LangGraph](https://docs.langchain.com/oss/python/langgraph/overview),
[LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence),
[CrewAI processes](https://docs.crewai.com/en/concepts/processes) and
[CrewAI Flows](https://docs.crewai.com/en/concepts/flows). The last row is our own judgment.
CrewAI was compared from its documentation and not tried.

**Choice: LangGraph**, with LangChain for the model connections. Three rules of this project
had to hold in code rather than in a prompt:

1. An unsafe question never reaches the supervisor.
2. Each specialist runs at most once, with no more than four in a turn.
3. No answer is shown before the compliance check.

In LangGraph each of these is an edge in the graph, so a test can prove it. A manager model
deciding the order would make them likely, not certain.

## Limits of this research

It is a short review of public pages, not a user study. No product was tested with real money,
and no one was interviewed. Feedback from real users belongs in
[acceptance-testing.md](acceptance-testing.md).
