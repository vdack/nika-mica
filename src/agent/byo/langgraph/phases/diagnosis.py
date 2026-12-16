from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware
from langchain_core.tools.structured import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from agent.byo.langgraph.middleware import TruncationRetryMiddleware
from agent.utils.template import OVERALL_DIAGNOSIS_PROMPT, SHELL_DIAGNOSIS_PROMPT
from agent.llm.model_factory import load_model
from agent.utils.mcp_client import load_session_mcp_config
from agent.utils.mcp_servers import harden_mcp_tools
from agent.protocols import DIAGNOSIS
from nika.mcp.diagnosis import diagnosis_interface
from nika.mcp.registry import DIAGNOSIS_HOST_SERVER
from nika.run_config.loader import get_run_config

load_dotenv()


class DiagnosisPhase:
    """LangChain ReAct worker for the diagnosis phase."""

    def __init__(
        self,
        session_id: str,
        llm_provider: str = "openai",
        model: str = "gpt-5-mini",
        scenario_name: str = "",
        reasoning_effort: str | None = None,
        max_tokens: int | None = None,
        max_steps: int = 20,
    ):
        mcp_server_config = load_session_mcp_config(
            session_id, scenario_name, phase=DIAGNOSIS
        )
        settings = get_run_config().agent
        self.prompt = OVERALL_DIAGNOSIS_PROMPT
        self.tool_names = None
        if settings.diagnosis_mode is not None:
            self.tool_names, reference = diagnosis_interface(settings)
            policy = settings.access.roles[settings.access.role]
            roles = ", ".join(policy.node_roles) or "none"
            ids = ", ".join(policy.node_ids) or "none"
            self.prompt = f"{SHELL_DIAGNOSIS_PROMPT}\nAllowed node roles: {roles} (* means all). Additional allowed node IDs: {ids}."
            if reference:
                self.prompt += "\nNode command reference:\n" + reference
            mcp_server_config = {
                DIAGNOSIS_HOST_SERVER: mcp_server_config[DIAGNOSIS_HOST_SERVER]
            }
        self.client = MultiServerMCPClient(connections=mcp_server_config)
        self.tools = None
        self.max_steps = max_steps
        self.llm = load_model(
            llm_provider=llm_provider,
            model=model,
            reasoning_effort=reasoning_effort,
            max_tokens=max_tokens,
        )

    async def load_tools(self):
        self.tools: list[StructuredTool] = await self.client.get_tools()
        if self.tool_names is not None:
            by_name = {tool.name: tool for tool in self.tools}
            self.tools = [by_name[name] for name in self.tool_names]
        harden_mcp_tools(self.tools)
        for tool in self.tools:
            tool.handle_tool_error = True
            tool.handle_validation_error = True

    def get_agent(self):
        # max_steps is LLM turns (same unit as eval ``steps`` / ``llm_end``).
        # LangGraph recursion_limit counts graph nodes, so enforce the budget
        # here with an explicit model-call limit.
        agent = create_agent(
            model=self.llm,
            system_prompt=self.prompt,
            tools=self.tools,
            name=DIAGNOSIS,
            # after_model hooks run in reverse order: list the retry first so
            # the call limit counts a truncated turn before it is re-prompted.
            middleware=[
                TruncationRetryMiddleware(),
                ModelCallLimitMiddleware(
                    run_limit=self.max_steps,
                    exit_behavior="error",
                ),
            ],
        )
        return agent
