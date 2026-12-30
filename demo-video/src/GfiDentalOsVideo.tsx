import React from 'react';
import { Sequence } from 'remotion';
import { Chrome } from './components/Chrome';
import { Chapter1Vision } from './scenes/Chapter1Vision';
import { Chapter2Governance } from './scenes/Chapter2Governance';
import { Chapter3VoiceTriage } from './scenes/Chapter3VoiceTriage';
import { Chapter4ClinicalAI } from './scenes/Chapter4ClinicalAI';
import { Chapter5ReportingHandoff } from './scenes/Chapter5ReportingHandoff';
import { Chapter6RlsOutbox } from './scenes/Chapter6RlsOutbox';
import { Chapter7Verification } from './scenes/Chapter7Verification';
import { Chapter8RoadmapClose } from './scenes/Chapter8RoadmapClose';

export const GfiDentalOsVideo: React.FC = () => {
  return (
    <Chrome>
      <Sequence from={0} durationInFrames={1050} name="01 - Executive Vision & Fragmentation">
        <Chapter1Vision />
      </Sequence>
      <Sequence from={1050} durationInFrames={1200} name="02 - DSO Command Center & Governance">
        <Chapter2Governance />
      </Sequence>
      <Sequence from={2250} durationInFrames={1200} name="03 - AI Voice Reception & Triage">
        <Chapter3VoiceTriage />
      </Sequence>
      <Sequence from={3450} durationInFrames={1200} name="04 - Odontogram & AI X-Ray Intelligence">
        <Chapter4ClinicalAI />
      </Sequence>
      <Sequence from={4650} durationInFrames={1200} name="05 - Clinical Reporting & Patient Handoff">
        <Chapter5ReportingHandoff />
      </Sequence>
      <Sequence from={5850} durationInFrames={1500} name="06 - PostgreSQL 17 RLS, Outbox & DLQ Replay">
        <Chapter6RlsOutbox />
      </Sequence>
      <Sequence from={7350} durationInFrames={1200} name="07 - Security Verification & CI Gates">
        <Chapter7Verification />
      </Sequence>
      <Sequence from={8550} durationInFrames={900} name="08 - Enterprise Roadmap & Executive Close">
        <Chapter8RoadmapClose />
      </Sequence>
    </Chrome>
  );
};
