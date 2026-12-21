from __future__ import annotations

import re
import sys
from datetime import (
    date,
    datetime,
    time
)
from decimal import Decimal
from enum import Enum
from typing import (
    Any,
    ClassVar,
    Literal,
    Optional,
    Union
)

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer
)


metamodel_version = "1.12.0"
version = "1.0.0"


class ConfiguredBaseModel(BaseModel):
    model_config = ConfigDict(
        serialize_by_alias = True,
        validate_by_name = True,
        validate_assignment = True,
        validate_default = True,
        extra = "forbid",
        arbitrary_types_allowed = True,
        use_enum_values = True,
        strict = False,
    )





class LinkMLMeta(RootModel):
    root: dict[str, Any] = {}
    model_config = ConfigDict(frozen=True)

    def __getattr__(self, key:str):
        return getattr(self.root, key)

    def __getitem__(self, key:str):
        return self.root[key]

    def __setitem__(self, key:str, value):
        self.root[key] = value

    def __contains__(self, key:str) -> bool:
        return key in self.root


linkml_meta = LinkMLMeta({'default_prefix': 'optz',
     'default_range': 'string',
     'description': 'Static causal, configuration, dependency, conflict, and '
                    'citation ontology for deterministic diagnosis and verified '
                    'tuning of Apache Spark 3.5.x.',
     'id': 'https://optz-spark.local/ontology/spark-3.5',
     'imports': ['linkml:types'],
     'license': 'https://www.apache.org/licenses/LICENSE-2.0',
     'name': 'optz_spark_ontology_3_5',
     'prefixes': {'linkml': {'prefix_prefix': 'linkml',
                             'prefix_reference': 'https://w3id.org/linkml/'},
                  'optz': {'prefix_prefix': 'optz',
                           'prefix_reference': 'https://optz-spark.local/ontology/spark-3.5#'},
                  'sh': {'prefix_prefix': 'sh',
                         'prefix_reference': 'http://www.w3.org/ns/shacl#'}},
     'source_file': 'ontology/spark_35_ontology.yaml',
     'title': 'Optz-Spark Apache Spark 3.5.x Domain Ontology'} )

class BottleneckFamily(str, Enum):
    BN_01 = "BN-01"
    """
    Data skew and AQE skew join failures
    """
    BN_02 = "BN-02"
    """
    Execution memory and disk spill
    """
    BN_03 = "BN-03"
    """
    Shuffle amplification and tiny partitions
    """
    BN_04 = "BN-04"
    """
    Broadcast join threshold, OOM, and timeout
    """
    BN_05 = "BN-05"
    """
    JVM GC pressure and memoryOverhead kills
    """
    BN_06 = "BN-06"
    """
    Small files and suboptimal partition sizing
    """
    BN_07 = "BN-07"
    """
    Catalyst optimizer and physical plan anti-patterns
    """
    BN_08 = "BN-08"
    """
    FetchFailed, executor loss, and driver bottlenecks
    """
    BN_09 = "BN-09"
    """
    Python UDF and serialization bottlenecks
    """
    BN_10 = "BN-10"
    """
    Caching misuse and unpersist leaks
    """


class SeverityLevel(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ConfigScope(str, Enum):
    STATIC = "STATIC"
    RUNTIME = "RUNTIME"


class ConfigStatus(str, Enum):
    ACTIVE = "ACTIVE"
    NEW_3_5 = "NEW_3_5"
    INTERNAL = "INTERNAL"
    DEPRECATED = "DEPRECATED"


class ConflictType(str, Enum):
    HARD_ERROR = "HARD_ERROR"
    RUNTIME_FAILURE = "RUNTIME_FAILURE"
    SILENT_NOOP = "SILENT_NOOP"
    SILENT_OVERRIDE = "SILENT_OVERRIDE"
    PERF_REGRESSION = "PERF_REGRESSION"
    DEPRECATED_KEY = "DEPRECATED_KEY"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class UnitType(str, Enum):
    MS = "MS"
    NS = "NS"
    BYTES = "BYTES"
    RATIO = "RATIO"
    COUNT = "COUNT"
    BOOLEAN = "BOOLEAN"
    SECONDS = "SECONDS"
    STRING = "STRING"



class OntologyEntity(ConfiguredBaseModel):
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'abstract': True, 'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class SparkConfig(OntologyEntity):
    """
    Verified Apache Spark 3.5.x configuration property.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_SparkConfig',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    config_key: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig']} })
    default_value: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig']} })
    value_type: UnitType = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig']} })
    valid_range: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig']} })
    scope: ConfigScope = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig']} })
    status: ConfigStatus = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig']} })
    replacement_key: Optional[str] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig']} })
    documented_in: list[str] = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig', 'RootCause', 'OptimizationAction']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('config_key')
    def pattern_config_key(cls, v):
        pattern=re.compile(r"^spark\.[a-zA-Z0-9._]+$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid config_key format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid config_key format: {v}"
            raise ValueError(err_msg)
        return v

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class Metric(OntologyEntity):
    """
    Normalized Parquet or SparkPlanInfo metric field.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_Metric',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    parquet_table: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Metric']} })
    column_name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Metric']} })
    unit: UnitType = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Metric']} })
    raw_json_unit: Optional[str] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['Metric']} })
    conversion_rule: Optional[str] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['Metric']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class Symptom(OntologyEntity):
    """
    Observable event-log or detection-rule anomaly.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_Symptom',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    detection_rule_id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Symptom']} })
    default_severity: SeverityLevel = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Symptom']} })
    measured_by: Optional[list[str]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['Symptom']} })
    indicates_causes: list[str] = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Symptom']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('detection_rule_id')
    def pattern_detection_rule_id(cls, v):
        pattern=re.compile(r"^(DR|PH)-[0-9]{2}$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid detection_rule_id format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid detection_rule_id format: {v}"
            raise ValueError(err_msg)
        return v

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class RootCause(OntologyEntity):
    """
    Underlying Spark 3.5.x internal execution cause.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_RootCause',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    bottleneck_family: BottleneckFamily = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['RootCause']} })
    mechanism: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['RootCause']} })
    resolved_by: list[str] = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['RootCause']} })
    evidenced_by_errors: Optional[list[str]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['RootCause']} })
    documented_in: list[str] = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig', 'RootCause', 'OptimizationAction']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class OptimizationAction(OntologyEntity):
    """
    Concrete config patch or PySpark/SQL code rewrite.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_OptimizationAction',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    action_type: str = Field(default=..., description="""CONFIG_PATCH or CODE_REWRITE or HYBRID.""", json_schema_extra = { "linkml_meta": {'domain_of': ['OptimizationAction']} })
    priority_order: int = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OptimizationAction']} })
    tunes_configs: Optional[list[str]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['OptimizationAction']} })
    incurs_tradeoffs: Optional[list[str]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['OptimizationAction']} })
    documented_in: list[str] = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['SparkConfig', 'RootCause', 'OptimizationAction']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class Tradeoff(OntologyEntity):
    """
    Secondary resource risk or correctness caveat of an action.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_Tradeoff',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    risk_level: RiskLevel = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Tradeoff']} })
    impacted_resource: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Tradeoff']} })
    mitigation_note: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['Tradeoff']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class DocSection(OntologyEntity):
    """
    Exact anchor inside apache/spark branch-3.5 docs/*.md.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_DocSection',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    doc_file: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['DocSection']} })
    section_anchor: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['DocSection']} })
    section_breadcrumb: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['DocSection']} })
    source_branch: Literal["branch-3.5"] = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['DocSection'], 'equals_string': 'branch-3.5'} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('doc_file')
    def pattern_doc_file(cls, v):
        pattern=re.compile(r"^docs/[a-z0-9\-]+\.md$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid doc_file format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid doc_file format: {v}"
            raise ValueError(err_msg)
        return v

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class ErrorSignature(OntologyEntity):
    """
    Normalized exception or task failure regex signature.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_ErrorSignature',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    regex_pattern: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ErrorSignature']} })
    source_event: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ErrorSignature']} })
    indicates_cause: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ErrorSignature']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class ConfigDependencyRule(OntologyEntity):
    """
    Reified DEPENDS_ON edge between Spark configs.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_ConfigDependencyRule',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    source_config: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigDependencyRule']} })
    depends_on_config: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigDependencyRule']} })
    condition_expr: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigDependencyRule']} })
    violation_effect: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigDependencyRule']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class ConfigConflictRule(OntologyEntity):
    """
    Reified CONFLICTS_WITH edge between Spark configs.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'class_uri': 'optz:Ontology_ConfigConflictRule',
         'from_schema': 'https://optz-spark.local/ontology/spark-3.5'})

    left_config: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigConflictRule']} })
    right_config: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigConflictRule']} })
    conflict_type: ConflictType = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigConflictRule']} })
    invariant_expr: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigConflictRule']} })
    resolution: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['ConfigConflictRule']} })
    id: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    name: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    description: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })
    spark_version: str = Field(default=..., json_schema_extra = { "linkml_meta": {'domain_of': ['OntologyEntity']} })

    @field_validator('spark_version')
    def pattern_spark_version(cls, v):
        pattern=re.compile(r"^3\.5(\.([0-9]+|x))?$")
        if isinstance(v, list):
            for element in v:
                if isinstance(element, str) and not pattern.search(element):
                    err_msg = f"Invalid spark_version format: {element}"
                    raise ValueError(err_msg)
        elif isinstance(v, str) and not pattern.search(v):
            err_msg = f"Invalid spark_version format: {v}"
            raise ValueError(err_msg)
        return v


class SparkOntologyDataset(ConfiguredBaseModel):
    """
    Container for a complete Apache Spark 3.5.x ontology graph.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'from_schema': 'https://optz-spark.local/ontology/spark-3.5',
         'tree_root': True})

    doc_sections: Optional[list[DocSection]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    metrics: Optional[list[Metric]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    configs: Optional[list[SparkConfig]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    tradeoffs: Optional[list[Tradeoff]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    actions: Optional[list[OptimizationAction]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    error_signatures: Optional[list[ErrorSignature]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    root_causes: Optional[list[RootCause]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    symptoms: Optional[list[Symptom]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    dependency_rules: Optional[list[ConfigDependencyRule]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })
    conflict_rules: Optional[list[ConfigConflictRule]] = Field(default=None, json_schema_extra = { "linkml_meta": {'domain_of': ['SparkOntologyDataset']} })


# Model rebuild
# see https://pydantic-docs.helpmanual.io/usage/models/#rebuilding-a-model
OntologyEntity.model_rebuild()
SparkConfig.model_rebuild()
Metric.model_rebuild()
Symptom.model_rebuild()
RootCause.model_rebuild()
OptimizationAction.model_rebuild()
Tradeoff.model_rebuild()
DocSection.model_rebuild()
ErrorSignature.model_rebuild()
ConfigDependencyRule.model_rebuild()
ConfigConflictRule.model_rebuild()
SparkOntologyDataset.model_rebuild()
