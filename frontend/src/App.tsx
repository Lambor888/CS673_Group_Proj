import { AuthPage } from './features/userAuth/AuthPage'
import { HomePage} from './features/userHomePage/HomePage'
import { LobbyPage} from './features/lobbyPage/LobbyPage'
import {GamePage } from './features/multiPlayerPage/GamePage'
import { ProfilePage } from './features/profilePage/ProfilePage'
import { UserInfoPage } from './features/userInfo/UserInfoPage'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { SinglePlayerRoundsPage } from './features/singlePlayer/SinglePlayerRoundsPage'
import { CapitalFinderPage } from './features/capfinder/CapitalFinderPage'
import { LeaderboardPage } from './features/leaderboard/LeaderboardPage'
import { FlagMatcherPage } from './features/flags/FlagMatcherPage'
import { CustomMapPage } from './features/customMap/CustomMapPage'
import { UploadLocationPage } from './features/customMap/UploadLocationPage'
import { CustomMapGamePage } from './features/customMap/CustomMapGamePage'
import {FeatureSelector} from './features/featureSelector/FeatureSelector'
import {FeatureGame} from './features/featureSelector/FeatureGame'

export default function App() { 
    return (
    <BrowserRouter>
      <Routes>
        <Route path="/authpage" element={<AuthPage />} />
        <Route path="/homepage" element={<HomePage />} />
        <Route path="/userinfo" element={<UserInfoPage />} />
        <Route path="/lobby/:id" element={<LobbyPage />} />
        <Route path="/game/:id" element={<GamePage />} />
        <Route path="/singleplayer" element={<SinglePlayerRoundsPage />} />
        <Route path="/capitalfinder" element={<CapitalFinderPage />} />
        <Route path="/leaderboard" element={<LeaderboardPage />} />
        <Route path="/flags" element={<FlagMatcherPage />} />
        <Route path="/custommap" element={<CustomMapPage />} />
        <Route path="/custommap/upload" element={<UploadLocationPage />} />
        <Route path="/custommap/play/:source/:tag" element={<CustomMapGamePage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/" element={<Navigate to="/authpage" />} />
        <Route path="/featurePractice" element={<FeatureSelector />} />
        <Route path="/featurePractice/:ind" element={<FeatureGame />} />
      </Routes>
    </BrowserRouter>
    );
}

