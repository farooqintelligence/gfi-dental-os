import React from 'react';
import { Composition } from 'remotion';
import { GfiDentalOsVideo } from './GfiDentalOsVideo';
import { GfiDentalOsPoster } from './GfiDentalOsPoster';
import { FPS, TOTAL_FRAMES } from './theme';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="GfiDentalOsDemo"
        component={GfiDentalOsVideo}
        durationInFrames={TOTAL_FRAMES}
        fps={FPS}
        width={1920}
        height={1080}
      />
      <Composition
        id="GfiDentalOsPoster"
        component={GfiDentalOsPoster}
        durationInFrames={1}
        fps={FPS}
        width={1920}
        height={1080}
      />
    </>
  );
};
