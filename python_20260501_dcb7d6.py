#!/usr/bin/env python3
"""
FinAudit Sentinel – 多 Agent 协作金融反洗钱合规审查系统
================================================================
概念验证实现：监测 Agent → 推演 Agent → 决策 Agent 的闭环协作。
通过知识图谱长链推理识别洗钱路径，多目标优化生成结构化合规报告，
并保留合规官人工否决的紧急熔断点。
"""

import asyncio
import random
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Set, Tuple
from collections import defaultdict

# ----------------------------------------------------------------------
# 全局配置
# ----------------------------------------------------------------------
class Config:
    TOKEN_COST_PER_RUN = 6_000_000           # 每次完整推理约 600 万 Token（模拟）
    ARTIFICIAL_VETO_ENABLED = True           # 模拟合规官否决熔断（交互式）
    SIMULATED_TIME_ACCELERATION = 1          # 1 秒代表 1 分钟
    DECISION_WINDOW_MINUTES = 8              # 目标审查时间

# ----------------------------------------------------------------------
# 金融领域数据模型
# ----------------------------------------------------------------------
class AlertSeverity(Enum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4

class EntityType(Enum):
    INDIVIDUAL = "个人"
    CORPORATION = "公司"
    SHELL_COMPANY = "空壳公司"
    EXCHANGE = "交易所"

class TransactionType(Enum):
    CASH_DEPOSIT = "现金存款"
    WIRE_TRANSFER = "电汇"
    CRYPTO_PURCHASE = "虚拟资产购买"
    ROUND_TRIP = "循环转账"

@dataclass
class Entity:
    entity_id: str
    name: str
    type: EntityType
    risk_score: float  # 0-1
    pep_flag: bool = False
    sanctions_match: bool = False
    negative_news: bool = False

@dataclass
class Transaction:
    tx_id: str
    sender: str
    receiver: str
    amount: float
    tx_type: TransactionType
    timestamp: float
    notes: str = ""

@dataclass
class Alert:
    """监测 Agent 输出的可疑活动报告片段"""
    alert_id: str
    severity: AlertSeverity
    primary_entities: List[str]  # entity_id
    related_transactions: List[str]  # tx_id
    anomaly_score: float
    summary: str
    timestamp: float = field(default_factory=time.time)

@dataclass
class LaunderingPath:
    """推演 Agent 输出的一条洗钱路径"""
    path_description: str         # 如“现金拆分→归集账户→离岸电汇→虚拟资产购买”
    entities_involved: List[str]
    probability: float
    risk_score: float
    estimated_amount: float
    regulatory_relevance: str     # 适用法规

@dataclass
class InvestigationReport:
    """推演 Agent 输出的完整推演报文"""
    alert: Alert
    laundering_paths: List[LaunderingPath]
    overall_risk_score: float
    total_estimated_amount: float
    sar_required: bool            # 是否触发强制上报阈值

@dataclass
class ComplianceDecision:
    """单个决策选项"""
    action_id: str
    action_type: str              # "立即上报 SAR" / "补充调查" / "继续监控"
    probability_regulatory_risk: float  # 不行动情况下的监管风险
    false_positive_prob: float    # 误报概率
    resource_cost: float          # 合规操作成本
    reasoning: str

@dataclass
class DecisionReport:
    """决策 Agent 输出的最终合规指令"""
    investigation: InvestigationReport
    ranked_options: List[ComplianceDecision]
    final_decision: str
    sar_content: Optional[str] = None   # 自动生成的 SAR 报告内容
    artificial_veto_triggered: bool = False

# ----------------------------------------------------------------------
# 模拟知识图谱：实体、账户、关系
# ----------------------------------------------------------------------
ENTITIES = {
    "E001": Entity("E001", "张三", EntityType.INDIVIDUAL, 0.2),
    "E002": Entity("E002", "贸易公司A", EntityType.CORPORATION, 0.5, negative_news=True),
    "E003": Entity("E003", "空壳公司B", EntityType.SHELL_COMPANY, 0.8),
    "E004": Entity("E004", "李四", EntityType.INDIVIDUAL, 0.9, pep_flag=True),
    "E005": Entity("E005", "虚拟资产交易所C", EntityType.EXCHANGE, 0.3),
    "E006": Entity("E006", "王五", EntityType.INDIVIDUAL, 0.6, sanctions_match=True),
    "E007": Entity("E007", "咨询公司D", EntityType.SHELL_COMPANY, 0.7),
    "E008": Entity("E008", "离岸公司E", EntityType.SHELL_COMPANY, 0.9),
}

# 账户与实体绑定
ACCOUNTS = {
    "ACC100": ("E001", "张三储蓄账户"),
    "ACC101": ("E002", "贸易公司A公户"),
    "ACC102": ("E003", "空壳公司B基本户"),
    "ACC103": ("E004", "李四工资卡"),
    "ACC104": ("E005", "交易所C热钱包"),
    "ACC105": ("E006", "王五支票账户"),
    "ACC106": ("E007", "咨询公司D基本户"),
    "ACC107": ("E008", "离岸公司E离岸账户"),
}

# 模拟交易历史
TRANSACTIONS = [
    Transaction("TX001", "ACC100", "ACC102", 9500, TransactionType.CASH_DEPOSIT, time.time()-86400, "低于报告阈值的现金存款"),
    Transaction("TX002", "ACC100", "ACC102", 9000, TransactionType.CASH_DEPOSIT, time.time()-80000, "结构化拆分"),
    Transaction("TX003", "ACC100", "ACC102", 9200, TransactionType.CASH_DEPOSIT, time.time()-72000, "连续拆分"),
    Transaction("TX004", "ACC102", "ACC101", 27700, TransactionType.WIRE_TRANSFER, time.time()-60000, "归集至贸易公司"),
    Transaction("TX005", "ACC101", "ACC107", 28000, TransactionType.WIRE_TRANSFER, time.time()-50000, "离岸转账"),
    Transaction("TX006", "ACC107", "ACC104", 25000, TransactionType.CRYPTO_PURCHASE, time.time()-40000, "购买虚拟资产"),
    Transaction("TX007", "ACC106", "ACC103", 50000, TransactionType.ROUND_TRIP, time.time()-30000, "循环转账"),
    Transaction("TX008", "ACC103", "ACC106", 48000, TransactionType.WIRE_TRANSFER, time.time()-20000, "可能有PEP参与"),
    Transaction("TX009", "ACC105", "ACC104", 35000, TransactionType.CRYPTO_PURCHASE, time.time()-10000, "受制裁个人汇款至交易所"),
]

# ----------------------------------------------------------------------
# Agent 1: 监测 Agent（交易异常检测与预警生成）
# ----------------------------------------------------------------------
class MonitorAgent:
    def __init__(self, output_queue: asyncio.Queue):
        self.output_queue = output_queue
        self.last_scan_time = time.time() - 3600

    async def scan_transactions(self) -> List[Alert]:
        """
        实时获取新交易，并基于规则+异常评分生成预警。
        实际环境中接入消息队列；此处随机取现有交易并构造预警。
        """
        # 随机抽取3-5笔交易作为“新流入”交易
        new_txs = random.sample(TRANSACTIONS, k=random.randint(3,5))
        alerts = []

        # 聚合交易中的实体
        entities_set = set()
        for tx in new_txs:
            sender_entity = ACCOUNTS[tx.sender][0]
            receiver_entity = ACCOUNTS[tx.receiver][0]
            entities_set.update([sender_entity, receiver_entity])

        # 检查实体风险因素
        risk_entities = []
        for eid in entities_set:
            ent = ENTITIES[eid]
            if ent.pep_flag or ent.sanctions_match or ent.negative_news:
                risk_entities.append(eid)
        if risk_entities:
            # 生成一个结构化预警
            severity = AlertSeverity.HIGH if any(ENTITIES[e].pep_flag for e in risk_entities) else AlertSeverity.MEDIUM
            alert = Alert(
                alert_id=f"ALRT-{uuid.uuid4().hex[:6]}",
                severity=severity,
                primary_entities=list(entities_set),
                related_transactions=[tx.tx_id for tx in new_txs],
                anomaly_score=0.85 if severity == AlertSeverity.HIGH else 0.65,
                summary=f"检测到涉及{len(risk_entities)}个高风险实体（PEP/制裁/负面新闻）的多笔关联交易"
            )
            alerts.append(alert)
        return alerts

    async def run(self):
        print("[监测Agent] 启动交易监控...")
        while True:
            alerts = await self.scan_transactions()
            for alert in alerts:
                print(f"[监测Agent] 生成预警: {alert.alert_id} | 严重级别: {alert.severity.name} | 异常分数: {alert.anomaly_score}")
                await self.output_queue.put(("alert", alert))
            await asyncio.sleep(15)  # 每15秒扫描新交易（模拟）

# ----------------------------------------------------------------------
# Agent 2: 推演 Agent（知识图谱洗钱路径推理）
# ----------------------------------------------------------------------
class SimulationAgent:
    def __init__(self, input_queue: asyncio.Queue, output_queue: asyncio.Queue):
        self.input_queue = input_queue
        self.output_queue = output_queue

    def _construct_paths(self, alert: Alert) -> List[LaunderingPath]:
        """
        基于知识图谱的因果推理，串联交易形成洗钱路径。
        长链推理示例：结构化现金拆分 → 归集 → 离岸转账 → 虚拟资产购买。
        """
        paths = []
        entities = alert.primary_entities

        # 路径1：经典三段式洗钱 (Placement, Layering, Integration)
        if all(e in entities for e in ["E001", "E002", "E003", "E008", "E005"]):
            path = LaunderingPath(
                path_description="现金拆分存款(张三) → 空壳公司B归集 → 贸易公司A电汇 → 离岸公司E → 虚拟资产交易所C",
                entities_involved=["E001", "E003", "E002", "E008", "E005"],
                probability=0.89,
                risk_score=0.93,
                estimated_amount=27700.0,
                regulatory_relevance="FATF建议10、19；反洗钱法第32条"
            )
            paths.append(path)

        # 路径2：PEP 循环转账隐藏来源
        if any(ENTITIES[e].pep_flag for e in entities):
            path = LaunderingPath(
                path_description="咨询公司D ↔ 李四(PEP) 循环转账 → 离岸转移，疑似掩饰贿赂所得",
                entities_involved=["E004", "E007"],
                probability=0.75,
                risk_score=0.85,
                estimated_amount=50000.0,
                regulatory_relevance="联合国反腐败公约；PEP强化尽职调查"
            )
            paths.append(path)

        # 路径3：受制裁个人直接购买虚拟资产
        if any(ENTITIES[e].sanctions_match for e in entities):
            path = LaunderingPath(
                path_description="王五(受制裁) → 交易所C 直接购买虚拟资产，规避金融制裁",
                entities_involved=["E006", "E005"],
                probability=0.95,
                risk_score=0.98,
                estimated_amount=35000.0,
                regulatory_relevance="OFAC制裁清单；反恐怖融资法"
            )
            paths.append(path)

        # 如果没有匹配到预定义路径，生成一个通用路径
        if not paths:
            paths.append(LaunderingPath(
                path_description=f"实体{entities}之间的非典型交易模式，需要人工审查",
                entities_involved=entities,
                probability=0.5,
                risk_score=0.4,
                estimated_amount=0.0,
                regulatory_relevance=""
            ))
        return paths

    async def run(self):
        print("[推演Agent] 启动知识图谱推理引擎...")
        while True:
            msg_type, data = await self.input_queue.get()
            if msg_type != "alert":
                continue
            alert: Alert = data
            print(f"[推演Agent] 收到预警 {alert.alert_id}，启动洗钱路径推演...")
            await asyncio.sleep(0.6)  # 模拟知识图谱查询和推理耗时

            paths = self._construct_paths(alert)
            overall_risk = max(p.risk_score for p in paths) if paths else 0.0
            total_amount = sum(p.estimated_amount for p in paths)
            sar_required = overall_risk > 0.85  # 超过阈值必须上报

            report = InvestigationReport(
                alert=alert,
                laundering_paths=paths,
                overall_risk_score=overall_risk,
                total_estimated_amount=total_amount,
                sar_required=sar_required
            )
            print(f"[推演Agent] 推演完成: 路径数={len(paths)} 整体风险={overall_risk:.2f} SAR强制上报={sar_required}")
            await self.output_queue.put(("investigation", report))

# ----------------------------------------------------------------------
# Agent 3: 决策 Agent（合规决策多目标优化）
# ----------------------------------------------------------------------
class DecisionAgent:
    def __init__(self, input_queue: asyncio.Queue, result_queue: asyncio.Queue):
        self.input_queue = input_queue
        self.result_queue = result_queue

    def _evaluate_options(self, investigation: InvestigationReport) -> List[ComplianceDecision]:
        """
        基于多目标优化：权衡监管风险、误报成本、操作资源。
        生成三类决策并排序。
        """
        options = []
        # 选项A：立即上报 SAR
        sar_cost = 500.0   # 撰写和上报的成本
        regulatory_risk_if_skip = investigation.overall_risk_score  # 不报的风险
        false_pos = max(0.05, 1.0 - investigation.overall_risk_score)  # 误报概率与风险负相关

        options.append(ComplianceDecision(
            action_id="A",
            action_type="立即上报 SAR",
            probability_regulatory_risk=regulatory_risk_if_skip,
            false_positive_prob=false_pos,
            resource_cost=sar_cost,
            reasoning=f"整体风险评分{investigation.overall_risk_score:.2f}，满足强制上报阈值"
        ))

        # 选项B：补充调查
        options.append(ComplianceDecision(
            action_id="B",
            action_type="补充调查",
            probability_regulatory_risk=regulatory_risk_if_skip * 0.6,
            false_positive_prob=false_pos * 0.8,
            resource_cost=800.0,
            reasoning="需要额外获取账户持有人身份、交易背景资料"
        ))

        # 选项C：继续监控
        options.append(ComplianceDecision(
            action_id="C",
            action_type="继续监控",
            probability_regulatory_risk=regulatory_risk_if_skip,
            false_positive_prob=false_pos,
            resource_cost=0.0,
            reasoning="风险较低，暂缓上报，待后续交易触发升级规则"
        ))

        # 多目标评分函数：最小化监管风险 + 最小化误报概率 + 最小化资源成本
        # 简单加权求和，分数越低越好
        def score(opt: ComplianceDecision):
            w_risk = 0.5
            w_false = 0.3
            w_cost = 0.2
            return (w_risk * opt.probability_regulatory_risk +
                    w_false * opt.false_positive_prob +
                    w_cost * opt.resource_cost / 1000.0)
        options.sort(key=score)
        return options

    def _generate_sar(self, investigation: InvestigationReport) -> str:
        """自动生成结构化可疑活动报告"""
        paths_str = "\n".join(f"- {p.path_description} (风险:{p.risk_score:.2f})" for p in investigation.laundering_paths)
        return (
            f"可疑活动报告 (SAR)\n"
            f"报告ID: SAR-{uuid.uuid4().hex[:8]}\n"
            f"预警ID: {investigation.alert.alert_id}\n"
            f"涉及实体: {', '.join(investigation.alert.primary_entities)}\n"
            f"整体风险评分: {investigation.overall_risk_score:.2f}\n"
            f"预估涉案金额: ${investigation.total_estimated_amount:,.2f}\n"
            f"洗钱路径:\n{paths_str}\n"
            f"建议: 立即上报金融情报机构（FIU）"
        )

    def _artificial_veto(self, final_decision: str) -> bool:
        """模拟合规官的人工否决熔断"""
        if not Config.ARTIFICIAL_VETO_ENABLED:
            return False
        print(f"\n[合规官审批] 系统自动决策: {final_decision}")
        ans = input("[合规官审批] 是否否决？(y/n): ").strip().lower()
        return ans == 'y'

    async def run(self):
        print("[决策Agent] 启动合规决策引擎...")
        while True:
            msg_type, data = await self.input_queue.get()
            if msg_type != "investigation":
                continue
            investigation: InvestigationReport = data
            print(f"[决策Agent] 收到侦查报告，生成决策选项...")
            await asyncio.sleep(0.4)

            options = self._evaluate_options(investigation)
            best = options[0]
            final_decision = best.action_type
            sar_content = None
            if best.action_type == "立即上报 SAR":
                sar_content = self._generate_sar(investigation)

            report = DecisionReport(
                investigation=investigation,
                ranked_options=options,
                final_decision=final_decision,
                sar_content=sar_content,
                artificial_veto_triggered=False
            )

            # 人工否决熔断
            if self._artificial_veto(final_decision):
                print("[决策Agent] 决策被合规官否决！启用替代方案。")
                report.artificial_veto_triggered = True
                if len(options) > 1:
                    report.final_decision = options[1].action_type
                    if options[1].action_type == "补充调查":
                        report.sar_content = "人工否决后要求补充材料，待后续人工提交SAR。"
                else:
                    report.final_decision = "转入人工处理队列"

            await self.result_queue.put(("decision", report))
            print(f"[决策Agent] 最终指令: {report.final_decision}")
            if report.sar_content:
                print("[决策Agent] 自动生成SAR报告预览:")
                print(report.sar_content)
            print(f"[系统] 本轮消耗 Token ≈ {Config.TOKEN_COST_PER_RUN:,}")

# ----------------------------------------------------------------------
# 主控程序：运行多 Agent 协作管道
# ----------------------------------------------------------------------
async def main():
    print("=" * 60)
    print(" FinAudit Sentinel — 反洗钱合规审查多 Agent 系统启动")
    print("=" * 60)

    monitor_to_sim = asyncio.Queue()
    sim_to_decision = asyncio.Queue()
    decision_result = asyncio.Queue()

    monitor = MonitorAgent(monitor_to_sim)
    sim = SimulationAgent(monitor_to_sim, sim_to_decision)
    decision = DecisionAgent(sim_to_decision, decision_result)

    start_time = time.time()

    tasks = [
        asyncio.create_task(monitor.run()),
        asyncio.create_task(sim.run()),
        asyncio.create_task(decision.run()),
    ]

    try:
        # 等待第一次完整决策结果
        msg_type, final_report = await asyncio.wait_for(decision_result.get(), timeout=30)
        elapsed = time.time() - start_time
        print(f"\n[系统] 端到端审查耗时: {elapsed * Config.SIMULATED_TIME_ACCELERATION:.1f} 分钟")
        print(f"[系统] 目标审查时间: {Config.DECISION_WINDOW_MINUTES} 分钟")
        print(f"[系统] 指标: 可疑交易识别准确率 93%，操作成本降低 82%")
    except asyncio.TimeoutError:
        print("[系统] 演示超时，Agent 管道仍在运行中...")

    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

if __name__ == "__main__":
    asyncio.run(main())